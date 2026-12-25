"""Testy pre jadro/siet/clenstvo.py (docs/CLENOVIA.md). Ľudia, domácnosti aj adresy sú vymyslení.

Zariadenie napodobňuje prístupový kľúč prehliadača: podpisuje presne to, čo WebAuthn, len bez človeka. Kľúč domu drží
podpisovač uzla.
"""

import hashlib
import json

import pytest

from test_siet_zapis import kod as uzol
from test_siet_zapis import par, sol

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

from siet import clenstvo as cl
from siet import podpisovac as po
from siet import zapis
from siet.zapis import ChybaSiete, proto

DEN0 = "2027-03-01T08:00:00Z"


def t(minut=0, dni=0):
    return cl.posun(DEN0, cl.timedelta(minutes=minut, days=dni))


def cislo(predpona, meno):
    """Náhodné číslo, aké má portál."""
    return cl._cislo_z(predpona, hashlib.sha256(meno.encode()).digest())


def odmietne(dovod, volanie, *args, **kw):
    with pytest.raises(ChybaSiete) as e:
        volanie(*args, **kw)
    assert e.value.dovod == dovod, str(e.value)


class Zariadenie:
    """Telefón jedného človeka s kľúčom pre jednu adresu."""

    def __init__(self, osoba, adresa, privatny=None):
        self.osoba, self.adresa = osoba, adresa
        self.privatny = privatny or ec.generate_private_key(ec.SECP256R1())
        der = self.privatny.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        self.kluc = {"verejny": proto.b64url(der), "adresa": adresa}
        self.kid = cl.id_kluca(self.kluc["verejny"])

    def potvrd(self, zaznam, predosla, *, vlajky=5, rp=None, **klient):
        udaje = {"type": "webauthn.get", "challenge": proto.b64url(cl.vyzva(zaznam, predosla)),
                 "origin": f"https://{self.adresa}", "crossOrigin": False, **klient}
        k = json.dumps(udaje).encode()
        rp = hashlib.sha256((rp or self.adresa.split(":")[0]).encode()).digest()
        overovac = rp + bytes([vlajky]) + bytes(4)
        data = overovac + hashlib.sha256(k).digest()
        ako = ((padding.PKCS1v15(), hashes.SHA256()) if isinstance(self.privatny, rsa.RSAPrivateKey)
               else (ec.ECDSA(hashes.SHA256()),))
        odpoved = {"klient": k, "overovac": overovac, "sig": self.privatny.sign(data, *ako)}
        return cl.zloz(zaznam, predosla, {"kluc": self.kid, **{m: proto.b64url(b) for m, b in odpoved.items()}})


class KlucDomu:
    """Človek bez prístupového kľúča: zmenu potvrdí v aplikácii Home Assistant a podpíše ju podpisovač uzla."""
    adresa = None

    def __init__(self, osoba, dom, poradie):
        self.osoba, self.poradie, self.kluce = osoba, poradie, po.KluceDomu(hashlib.sha256(dom.encode()).digest())
        self.kluc = {"verejny": self.kluce.verejny(poradie), "adresa": None}
        self.kid = cl.id_kluca(self.kluc["verejny"])

    def potvrd(self, zaznam, predosla, **zle):
        sig = self.kluce.podpis(self.poradie, proto.b64url(cl.vyzva(zaznam, predosla)))
        return cl.zloz(zaznam, predosla, {"kluc": self.kid, "klient": None, "overovac": None, "sig": sig, **zle})


class Dom:
    """Uzol, na ktorom domácnosť beží: drží reťaz a prijíma do nej potvrdené listiny."""

    def __init__(self, meno, zakladatel, kedy=DEN0, na=None, cislo_=None, od_cisla=0, vlastna_adresa=True):
        self.meno, self.adresa, self.uzol = meno, f"{meno}.example.com" if vlastna_adresa else None, na or uzol(meno)
        self.tel = {zakladatel: Zariadenie(cislo("o_", zakladatel), self.adresa) if vlastna_adresa else
                    KlucDomu(cislo("o_", zakladatel), meno, 0)}
        z = self.tel[zakladatel]
        zaznam = {"druh": "zalozenie", "domacnost": cislo_, "cislo": od_cisla, "osoba": z.osoba, "kluc": z.kluc,
                  "obnova": par(meno + " kod").jwk["x"], "uzol": self.uzol, "sol": sol(meno), "kedy": kedy}
        self.d = cl.Domacnost([z.potvrd(zaznam, None)], self.uzol)

    @property
    def cislo(self):
        return self.d.cislo

    def listina(self, kto, druh, kedy, /, **polia):
        return self.tel[kto].potvrd(self.d.novy(druh, kedy, **polia), self.d.hlava)

    def urob(self, kto, druh, kedy, **polia):
        self.d = self.d.prijmi(self.listina(kto, druh, kedy, **polia), kedy)
        return self

    def clen(self, kto, koho, uloha, kedy, **polia):
        """Listina členstva, ešte neprijatá."""
        return self.listina(kto, "clenstvo", kedy, osoba=cislo("o_", koho), uloha=uloha,
                            kto=self.tel[kto].osoba, **polia)

    def pozvi(self, kto, koho, kedy, meno=None):
        """Pozvánka a nový kľúč na telefóne pozvaného."""
        self.urob(kto, "pozvanka", kedy, osoba=cislo("o_", koho), kod=cl.odtlacok_kodu(sol(kedy)),
                  do=cl.posun(kedy, cl.POZVANKA))
        tel = self.tel[meno or koho] = Zariadenie(cislo("o_", koho), self.adresa)
        return self.urob(meno or koho, "kluc", kedy, osoba=tel.osoba, kluc=tel.kluc, kod=sol(kedy))

    def pridaj(self, kto, koho, uloha, kedy, **polia):
        self.d = self.d.prijmi(self.clen(kto, koho, uloha, kedy, **polia), kedy)
        self.pozvi(kto, koho, kedy)
        if uloha == "vlastnik":
            self.prijmi_spravu(koho, kedy)
        return self

    def pridaj_bez_kluca(self, kto, koho, uloha, kedy, **polia):
        """Člen s kľúčom domu: správca zapíše členstvo aj kľúč, nový člen nerobí nič."""
        self.d = self.d.prijmi(self.clen(kto, koho, uloha, kedy, **polia), kedy)
        tel = self.tel[koho] = KlucDomu(cislo("o_", koho), self.meno, len(self.d.stav.pouzite))
        return self.urob(kto, "kluc", kedy, osoba=tel.osoba, kluc=tel.kluc, kod=None)

    def prijmi_spravu(self, kto, kedy):
        osoba = self.tel[kto].osoba
        return self.urob(kto, "prijatie", kedy, osoba=osoba, ponuka=self.d.stav.ponuky[osoba], obnova=None)

    def smie(self, kto, co, kde=None, kedy=t(999)):
        return self.d.smie(cislo("o_", kto), co, kde, kedy)


def bez_zmeny(dom, dovod, listina, teraz=None):
    pred = dom.d.hlava
    odmietne(dovod, dom.d.prijmi, listina, teraz)
    assert dom.d.hlava == pred


@pytest.fixture
def breza():
    """Adam je zakladateľ, Beáta druhá správkyňa, Cyril dospelý."""
    return Dom("breza", "Adam").pridaj("Adam", "Beáta", "vlastnik", t(1)).pridaj("Adam", "Cyril", "dospely", t(2))


# --- príklad majiteľa projektu -----------------------------------------------------------------------------


def test_sest_domacnosti_traja_ludia_a_vypadok_uzla():
    """Adam spravuje šesť domácností, Beáta tri z nich, Cyril je len členom troch iných. Dve malé
    domácnosti bežia na jednom uzle."""
    mena = ("breza", "buk", "dub", "jasen", "lipa", "topol")
    domy = {m: Dom(m, "Adam", na=uzol("buk") if m == "dub" else None) for m in mena}
    for m in mena[:3]:
        domy[m].pridaj("Adam", "Beáta", "vlastnik", t(1))
    for m in mena[3:]:
        domy[m].pridaj("Adam", "Cyril", "dospely", t(1))
    vidi = {kto: [m for m in mena if domy[m].smie(kto, "vidiet")] for kto in ("Adam", "Beáta", "Cyril", "Dana")}
    assert vidi == {"Adam": list(mena), "Beáta": list(mena[:3]), "Cyril": list(mena[3:]), "Dana": []}
    assert domy["buk"].smie("Beáta", "clenovia") and not domy["lipa"].smie("Cyril", "clenovia")
    assert domy["buk"].cislo != domy["dub"].cislo and domy["buk"].uzol == domy["dub"].uzol
    # Listina jednej domácnosti v druhej neplatí, ani keď bežia na tom istom uzle.
    bez_zmeny(domy["dub"], "domacnost", domy["buk"].tel["Adam"].potvrd(
        domy["buk"].d.novy("novy_kod", t(2), obnova=par("x").jwk["x"]), domy["dub"].d.hlava))
    del domy["breza"]       # výpadok uzla: ostatné majú všetko, čo potrebujú
    assert domy["buk"].smie("Beáta", "ovladat", "kuchyna") and domy["topol"].smie("Cyril", "ovladat", "kuchyna")


def test_retaz_si_overi_kazdy_a_cislo_je_z_listiny(breza):
    kopia = cl.Domacnost(json.loads(json.dumps(breza.d.listiny)), zaklad=breza.d.zaklad)
    assert kopia.stav == breza.d.stav and kopia.hlava == breza.d.hlava
    assert breza.cislo == cl._cislo_z("d_", bytes.fromhex(breza.d.zaklad))
    assert cl.OSOBA(cl.cislo_osoby(breza.tel["Adam"].kluc["verejny"])) and cl.OSOBA(cl.nahodne_cislo("o_"))
    assert not kopia.smie(breza.tel["Adam"].osoba, "vidiet", None, t(9))   # právo sa hodnotí len na uzle domácnosti
    zmenena = json.loads(json.dumps(breza.d.listiny))
    zmenena[1]["cislo"] = 7
    odmietne("podpis", cl.Domacnost, zmenena)
    odmietne("vetva", cl.Domacnost, breza.d.listiny[:2] + breza.d.listiny[3:])     # vynechaná listina
    odmietne("retaz", cl.Domacnost, breza.d.listiny[1:])
    odmietne("retaz", cl.Domacnost, [])
    odmietne("retaz", cl.Domacnost, Dom("cudzia", "Eva", cislo_=breza.cislo).d.listiny, zaklad=breza.d.zaklad)


def test_prevod_z_portalu_necha_cisla():
    dom = Dom("buk", "Adam", cislo_=cislo("d_", "z portálu"), od_cisla=41)
    dom.pridaj("Adam", "Cyril", "dospely", t(1))
    z, _ = cl.rozober(dom.d.listiny[1])
    assert (dom.cislo, z["cislo"]) == (cislo("d_", "z portálu"), 42)
    assert set(z) == {"domacnost", "cislo", "osoba", "uloha", "prava", "miestnosti", "od", "do", "stav",
                      "kto", "kedy"}


# --- práva ----------------------------------------------------------------------------------------------------


def test_predvolene_prava_podla_uloh(breza):
    breza.pridaj("Adam", "Ema", "dieta", t(3), miestnosti=["izba"])
    breza.pridaj("Adam", "Filip", "host", t(4), do=t(dni=2))
    breza.pridaj("Adam", "Gita", "technik", t(5), do=t(dni=1))
    def ma(kto, kde):
        return {p for p in cl.PRAVA if breza.smie(kto, p, kde)}
    assert ma("Beáta", None) == set(cl.PRAVA)
    assert ma("Cyril", "izba") == {"ovladat", "vidiet", "kurenie", "kamery", "budik", "citlive"}
    assert ma("Ema", "izba") == {"ovladat", "vidiet", "budik"}
    assert ma("Ema", "kuchyna") == ma("Ema", None) == {"budik"}
    assert ma("Filip", None) == {"vidiet"}
    assert ma("Gita", None) == {"vidiet", "zariadenia"} and ma("Gita", cl.OPRAVY) >= {"dom"}
    assert [kto for kto in ("Beáta", "Cyril", "Ema", "Filip", "Gita") if breza.smie(kto, "vidiet", cl.LUDIA)] == ["Beáta", "Cyril"]
    assert cl.POTVRDIT == {"citlive"}
    odmietne("pravo", breza.smie, "Adam", "odomknut")


def test_jednotlive_pravo_miestnosti_a_cas(breza):
    breza.pridaj("Adam", "Dana", "dospely", t(3), prava={"kamery": False, "plan": True},
                 miestnosti=["izba", "kuchyna"], od=t(60), do=t(120))
    assert [breza.smie("Dana", "ovladat", "izba", t(m)) for m in (59, 60, 119, 120)] == [False, True, True, False]
    assert not breza.smie("Dana", "ovladat", "pivnica", t(60)) and not breza.smie("Dana", "ovladat", None, t(60))
    assert not breza.smie("Dana", "kamery", "izba", t(60)) and breza.smie("Dana", "plan", None, t(60))


@pytest.mark.parametrize("uloha, polia, dovod", [
    ("dieta", {"prava": {"citlive": True}}, "pravo"), ("dieta", {"prava": {"kamery": True}}, "pravo"),
    ("technik", {"do": t(dni=1), "prava": {"kamery": True}}, "pravo"),
    ("dospely", {"prava": {"clenovia": True}}, "pravo"),
    ("technik", {}, "platnost"), ("host", {}, "platnost"),
    ("dospely", {"od": t(9), "do": t(9)}, "platnost"),
    ("vlastnik", {"do": t(dni=1)}, "vlastnik"), ("vlastnik", {"prava": {"clenovia": False}}, "vlastnik"),
    ("kral", {}, "tvar"), ("dospely", {"prava": {"lietat": True}}, "tvar"),
    ("dospely", {"miestnosti": ["izba", "izba"]}, "tvar")])
def test_nedovolene_clenstvo_sa_ani_nepripravi(breza, uloha, polia, dovod):
    odmietne(dovod, breza.clen, "Adam", "Hana", uloha, t(3), **polia)


def test_dieta_a_zamok_ani_ked_listinu_podpise_spravca(breza):
    """Kontrola je aj pri prijatí, nielen v aplikácii, ktorá listinu pripravila."""
    breza.pridaj("Adam", "Ema", "dieta", t(3), miestnosti=["chodba"])
    assert not breza.smie("Ema", "citlive", "chodba")
    zaznam = {**breza.d.novy("clenstvo", t(4), osoba=cislo("o_", "Ema"), uloha="dieta", miestnosti=["chodba"],
                             kto=breza.tel["Adam"].osoba), "prava": {"citlive": True}}
    bez_zmeny(breza, "pravo", breza.tel["Adam"].potvrd(zaznam, breza.d.hlava))


def test_technik_po_case(breza):
    breza.pridaj("Adam", "Gita", "technik", t(3), do=t(60))
    assert breza.smie("Gita", "dom", cl.OPRAVY, t(59)) and not breza.smie("Gita", "dom", cl.OPRAVY, t(60))
    kid = breza.tel["Gita"].kid
    assert breza.d.kto_je(kid, t(59)) == cislo("o_", "Gita") and breza.d.kto_je(kid, t(60)) is None


def test_zrusenie_plati_hned_aj_ked_hodiny_meskaju(breza):
    stara = breza.d.listiny[5]      # udelenie Cyrilovi
    assert cl.rozober(stara)[0]["osoba"] == cislo("o_", "Cyril")
    breza.d = breza.d.prijmi(breza.clen("Beáta", "Cyril", "dospely", t(5), stav="zrusene"), t(5))
    assert not breza.smie("Cyril", "vidiet", None, t(3))
    breza.d = breza.d.prijmi(stara, t(6))       # známa listina nič nevráti
    assert not breza.smie("Cyril", "vidiet") and breza.d.kto_je(breza.tel["Cyril"].kid, t(6)) is None
    znova = {k: v for k, v in stara.items() if k != "podpis"}       # ani podpísaná znova so starým číslom
    bez_zmeny(breza, "cislo", breza.tel["Adam"].potvrd({**znova, "kedy": t(6)}, breza.d.hlava))
    breza.d = breza.d.prijmi(breza.clen("Adam", "Cyril", "dospely", t(7)), t(7))
    assert breza.d.kto_je(breza.tel["Cyril"].kid, t(8)) is None     # po návrate treba nový kľúč


# --- podpis ------------------------------------------------------------------------------------------------------


def test_podvrhnuta_listina(breza):
    adam, cyril = breza.tel["Adam"], breza.tel["Cyril"]
    zaznam = breza.d.novy("clenstvo", t(3), osoba=cislo("o_", "Hana"), uloha="dospely", kto=adam.osoba)
    hlava = breza.d.hlava
    bez_zmeny(breza, "pravo", cyril.potvrd({**zaznam, "kto": cyril.osoba}, hlava))      # člen nie je správca
    bez_zmeny(breza, "pravo", cyril.potvrd(zaznam, hlava))
    bez_zmeny(breza, "kto", breza.tel["Beáta"].potvrd(zaznam, hlava))
    bez_zmeny(breza, "kluc", Zariadenie(adam.osoba, breza.adresa).potvrd(zaznam, hlava))
    dobra = adam.potvrd(zaznam, hlava)
    cudzia = breza.tel["Beáta"].potvrd(zaznam, hlava)
    zle = [{**dobra, "uloha": "vlastnik"},
           {**dobra, "podpis": {**cudzia["podpis"], "kluc": adam.kid}},
           {**dobra, "podpis": {**dobra["podpis"], "klient": None}},
           adam.potvrd(zaznam, hlava, vlajky=1),                    # bez odtlačku prsta alebo tváre
           adam.potvrd(zaznam, hlava, rp="example.com"),
           adam.potvrd(zaznam, hlava, origin="https://inde.example.com"),
           adam.potvrd(zaznam, hlava, type="webauthn.create"),
           adam.potvrd(zaznam, hlava, crossOrigin=True),
           adam.potvrd(zaznam, hlava, challenge=proto.b64url(bytes(32)))]
    for listina in zle:
        bez_zmeny(breza, "podpis", listina)
    bez_zmeny(breza, "tvar", {**dobra, "navyse": 1})
    bez_zmeny(breza, "tvar", {**dobra, "druh": "clenstvo"})
    bez_zmeny(breza, "tvar", {**dobra, "druh": ["kluc"]})
    bez_zmeny(breza, "tvar", zaznam)
    bez_zmeny(breza, "cas", dobra, t(20))
    bez_zmeny(breza, "cas", adam.potvrd({**zaznam, "kedy": t(1)}, hlava))
    assert breza.d.prijmi(dobra, t(3)).smie(cislo("o_", "Hana"), "ovladat", "izba", t(3))


def test_kluc_rsa_a_neplatne_kluce(breza):
    windows = Zariadenie(breza.tel["Cyril"].osoba, breza.adresa, rsa.generate_private_key(65537, 2048))
    breza.urob("Cyril", "kluc", t(3), osoba=windows.osoba, kluc=windows.kluc, kod=None)
    breza.tel["Cyril"] = windows
    breza.urob("Cyril", "polozka", t(4), polozka="pritomnost", zapnute=False, osoba=windows.osoba)
    slaba = Zariadenie("", breza.adresa, ec.generate_private_key(ec.SECP384R1()))
    for kluc in (slaba.kluc, {**windows.kluc, "verejny": "AAAA"}, {**windows.kluc, "adresa": "192.0.2.10"},
                 {**windows.kluc, "adresa": "breza.example.com:443"}, {**windows.kluc, "verejny": "A"}):
        assert not cl.KLUC_ZARIADENIA(kluc)
    assert cl.ADRESA("breza.example.com:8443") and not cl.ADRESA("breza.example.com:99999")


# --- správcovia ------------------------------------------------------------------------------------------------------


def test_subeh_dvoch_spravcov_zrusenie_vyhrava_v_kazdom_poradi(breza):
    udelenie = breza.clen("Adam", "Cyril", "dospely", t(3), prava={"plan": True})
    zrusenie = breza.clen("Beáta", "Cyril", "dospely", t(3), stav="zrusene")
    prvy = breza.d.prijmi(udelenie, t(3)).prijmi(zrusenie, t(3))
    assert prvy.vytlacena == udelenie and not prvy.smie(cislo("o_", "Cyril"), "vidiet", None, t(4))
    druhy = breza.d.prijmi(zrusenie, t(3))
    odmietne("cislo", druhy.prijmi, udelenie, t(3))
    assert druhy.stav == prvy.stav and druhy.hlava == prvy.hlava
    assert breza.d.prijmi(udelenie).dobehni(prvy.listiny).hlava == prvy.hlava       # kópia s vytlačeným udelením


def test_subeh_noveho_clena_a_zrusenia_ineho(breza):
    udelenie = breza.clen("Adam", "Hana", "dospely", t(3))
    zrusenie = breza.clen("Beáta", "Cyril", "dospely", t(3), stav="zrusene")
    po = breza.d.prijmi(udelenie, t(3)).prijmi(zrusenie, t(3))
    assert po.vytlacena == udelenie and set(po.stav.clenovia) == {cislo("o_", "Adam"), cislo("o_", "Beáta")}


def test_kto_o_spravu_prisiel_nevrati_ju_subehom(breza):
    znizenie = breza.clen("Adam", "Beáta", "dospely", t(3))
    pomsta = breza.clen("Beáta", "Cyril", "dospely", t(3), stav="zrusene")
    vlastne = breza.clen("Beáta", "Beáta", "dospely", t(3), stav="zrusene")
    breza.d = breza.d.prijmi(znizenie, t(3))
    bez_zmeny(breza, "cislo", pomsta, t(3))         # zmena iného člena sa súbehom nestratí
    bez_zmeny(breza, "cislo", vlastne, t(3))        # a kto správcom už nie je, nenahradí nič
    assert breza.d.stav.uloha(cislo("o_", "Beáta"), t(4)) == "dospely" and breza.d.stav.treba_novy_kod


def test_subeh_dvoch_zruseni_prve_plati(breza):
    a = breza.clen("Adam", "Cyril", "dospely", t(3), stav="zrusene")
    b = breza.clen("Beáta", "Cyril", "dospely", t(3), stav="zrusene")
    breza.d = breza.d.prijmi(a, t(3))
    bez_zmeny(breza, "cislo", b, t(3))
    breza.d = breza.d.prijmi(breza.clen("Adam", "Dana", "dospely", t(4)), t(4))
    bez_zmeny(breza, "cislo", b, t(4))              # staršie miesto v reťazi je už uzavreté


def test_posledny_spravca_a_zakladatel():
    dom = Dom("buk", "Adam")
    bez_zmeny(dom, "posledny", dom.clen("Adam", "Adam", "vlastnik", t(1), stav="zrusene"))
    bez_zmeny(dom, "posledny", dom.clen("Adam", "Adam", "dospely", t(1)))
    dom.d = dom.d.prijmi(dom.clen("Adam", "Beáta", "vlastnik", t(1)), t(1))
    dom.pozvi("Adam", "Beáta", t(2))
    bez_zmeny(dom, "posledny", dom.clen("Adam", "Adam", "dospely", t(3)))        # Beáta správu ešte neprijala
    assert dom.smie("Beáta", "citlive", "chodba") and not dom.smie("Beáta", "clenovia")
    dom.prijmi_spravu("Beáta", t(4))
    assert dom.smie("Beáta", "clenovia")
    for uloha, stav in (("dospely", "plati"), ("vlastnik", "zrusene")):
        bez_zmeny(dom, "zakladatel", dom.clen("Beáta", "Adam", uloha, t(5), stav=stav))
        bez_zmeny(dom, "zakladatel", dom.clen("Adam", "Adam", uloha, t(5), stav=stav))
    adam = cislo("o_", "Adam")
    bez_zmeny(dom, "zakladatel", dom.listina("Beáta", "kluc_koniec", t(5), osoba=adam, kluc=dom.tel["Adam"].kid))
    bez_zmeny(dom, "zakladatel", dom.listina("Beáta", "pozvanka", t(5), osoba=adam, do=t(60),
                                             kod=cl.odtlacok_kodu(sol("x"))))
    bez_zmeny(dom, "zakladatel", dom.listina("Beáta", "novy_kod", t(5), obnova=par("jej").jwk["x"]))
    bez_zmeny(dom, "zakladatel", dom.listina("Beáta", "zakladatel", t(5), osoba=cislo("o_", "Beáta")))
    bez_zmeny(dom, "posledny", dom.listina("Adam", "kluc_koniec", t(5), osoba=adam, kluc=dom.tel["Adam"].kid))


def test_odovzdanie_spravy_firme(breza):
    """Dočasný správca odovzdá firmu jej človeku a odíde."""
    beata, stary_kod = cislo("o_", "Beáta"), breza.d.stav.obnova
    bez_zmeny(breza, "zakladatel", breza.listina("Adam", "zakladatel", t(3), osoba=cislo("o_", "Cyril")))
    breza.urob("Adam", "zakladatel", t(3), osoba=beata)
    ponuka = breza.d.hlava
    assert breza.d.stav.zakladatel == cislo("o_", "Adam")       # kým neprijme, nič sa nemení
    bez_zmeny(breza, "ponuka", breza.listina("Cyril", "prijatie", t(4), osoba=cislo("o_", "Cyril"),
                                             ponuka=ponuka, obnova=None))
    for obnova in (None, stary_kod):
        bez_zmeny(breza, "kod", breza.listina("Beáta", "prijatie", t(4), osoba=beata, ponuka=ponuka, obnova=obnova))
    breza.urob("Beáta", "prijatie", t(4), osoba=beata, ponuka=ponuka, obnova=par("firma nový kód").jwk["x"])
    assert (breza.d.stav.zakladatel, breza.d.stav.obnova) == (beata, par("firma nový kód").jwk["x"])
    breza.d = breza.d.prijmi(breza.clen("Adam", "Adam", "vlastnik", t(5), stav="zrusene"), t(5))
    assert not breza.smie("Adam", "vidiet") and breza.smie("Beáta", "dom")
    assert breza.d.stav.treba_novy_kod
    bez_zmeny(breza, "kod", breza.listina("Beáta", "novy_kod", t(6), obnova=breza.d.stav.obnova))
    assert not breza.urob("Beáta", "novy_kod", t(6), obnova=par("ďalší").jwk["x"]).d.stav.treba_novy_kod


def test_ponuka_zakladatelstva_zanikne_so_spravou(breza):
    breza.urob("Adam", "zakladatel", t(3), osoba=cislo("o_", "Beáta"))
    ponuka = breza.d.hlava
    breza.d = breza.d.prijmi(breza.clen("Adam", "Beáta", "dospely", t(4)), t(4))
    bez_zmeny(breza, "ponuka", breza.listina("Beáta", "prijatie", t(5), osoba=cislo("o_", "Beáta"), ponuka=ponuka,
                                             obnova=par("n").jwk["x"]))


# --- zariadenia a obnova -------------------------------------------------------------------------------------------------


def test_pozvanka_plati_raz_a_kratko(breza):
    ema = cislo("o_", "Ema")
    kod = cl.odtlacok_kodu(sol("kód"))
    bez_zmeny(breza, "clen", breza.listina("Adam", "pozvanka", t(3), osoba=ema, kod=kod, do=t(60)))
    breza.d = breza.d.prijmi(breza.clen("Adam", "Ema", "host", t(3), od=t(dni=1), do=t(dni=9)), t(3))
    bez_zmeny(breza, "pravo", breza.listina("Cyril", "pozvanka", t(3), osoba=ema, kod=kod, do=t(60)))
    bez_zmeny(breza, "platnost", breza.listina("Adam", "pozvanka", t(3), osoba=ema, kod=kod, do=t(dni=8)))
    breza.urob("Adam", "pozvanka", t(3), osoba=ema, kod=kod, do=t(60))
    tel = breza.tel["Ema"] = Zariadenie(ema, breza.adresa)
    def vstup(kedy, kod):
        return breza.listina("Ema", "kluc", kedy, osoba=ema, kluc=breza.tel["Ema"].kluc, kod=kod)
    bez_zmeny(breza, "pozvanka", vstup(t(4), sol("iný")))
    bez_zmeny(breza, "pozvanka", vstup(t(60), sol("kód")))
    breza.tel["Ema"] = Zariadenie(ema, "buk.example.com")
    bez_zmeny(breza, "adresa", vstup(t(4), sol("kód")))
    breza.tel["Ema"] = tel
    breza.d = breza.d.prijmi(vstup(t(4), sol("kód")), t(4))     # telefón si pripraví aj deň vopred
    assert not breza.smie("Ema", "vidiet", None, t(5)) and breza.smie("Ema", "vidiet", None, t(dni=1))
    breza.tel["Ema"] = Zariadenie(ema, breza.adresa)
    bez_zmeny(breza, "pozvanka", vstup(t(5), sol("kód")))


def test_zariadenie_si_prida_clovek_sam(breza):
    cyril, tablet = cislo("o_", "Cyril"), Zariadenie(cislo("o_", "Cyril"), breza.adresa)
    bez_zmeny(breza, "pravo", breza.listina("Adam", "kluc", t(3), osoba=cyril, kluc=tablet.kluc, kod=None))
    breza.urob("Cyril", "kluc", t(3), osoba=cyril, kluc=tablet.kluc, kod=None)
    assert breza.d.vidi_osobne(tablet.kid, cyril, t(4))
    breza.urob("Cyril", "kluc_koniec", t(4), osoba=cyril, kluc=tablet.kid)
    bez_zmeny(breza, "kluc", breza.listina("Cyril", "kluc_koniec", t(5), osoba=cyril, kluc=tablet.kid))
    bez_zmeny(breza, "kluc", breza.listina("Cyril", "kluc", t(5), osoba=cyril, kluc=tablet.kluc, kod=None))
    bez_zmeny(breza, "pravo", breza.listina("Cyril", "kluc_koniec", t(5), osoba=cislo("o_", "Beáta"),
                                            kluc=breza.tel["Beáta"].kid))


def test_strateny_telefon_a_osobne_veci(breza):
    cyril, stary = cislo("o_", "Cyril"), breza.tel["Cyril"].kid
    assert breza.d.vidi_osobne(stary, cyril, t(3)) and not breza.d.vidi_osobne(breza.tel["Adam"].kid, cyril, t(3))
    breza.urob("Beáta", "kluc_koniec", t(3), osoba=cyril, kluc=stary)
    assert breza.d.kto_je(stary, t(4)) is None and not breza.d.vidi_osobne(stary, cyril, t(4))
    breza.pozvi("Beáta", "Cyril", t(4))
    novy = breza.tel["Cyril"].kid
    assert breza.d.kto_je(novy, t(5)) == cyril and breza.smie("Cyril", "ovladat", "izba")
    dalsi = Zariadenie(cyril, breza.adresa)                     # čakanie neobíde ani ďalšie zariadenie
    breza.urob("Cyril", "kluc", t(6), osoba=cyril, kluc=dalsi.kluc, kod=None)
    for kid in (novy, dalsi.kid):
        assert not breza.d.vidi_osobne(kid, cyril, t(7)) and breza.d.vidi_osobne(kid, cyril, t(4, dni=7))


def test_obnovovaci_kod_vrati_pristup_a_vymeni_sa(breza):
    adam, stary, tel = cislo("o_", "Adam"), breza.tel["Adam"].kid, Zariadenie(cislo("o_", "Adam"), breza.adresa)
    def obnov(kod, osoba=adam, nova="po obnove"):
        z = breza.d.novy("obnova", t(3), osoba=osoba, kluc=tel.kluc, obnova=par(nova).jwk["x"])
        return cl.podpis_kodom(z, breza.d.hlava, par(kod))
    bez_zmeny(breza, "podpis", obnov("cudzí kód"))
    bez_zmeny(breza, "clen", obnov("breza kod", osoba=cislo("o_", "Cyril")))
    bez_zmeny(breza, "kod", obnov("breza kod", nova="breza kod"))
    breza.d = breza.d.prijmi(obnov("breza kod"), t(3))
    breza.tel["Adam"] = tel
    assert breza.d.kto_je(stary, t(4)) is None and breza.d.kto_je(tel.kid, t(4)) == adam
    bez_zmeny(breza, "podpis", obnov("breza kod", nova="ešte raz"))         # kód platí raz
    breza.urob("Adam", "pozvanka", t(4), osoba=cislo("o_", "Cyril"), kod=cl.odtlacok_kodu(sol("k")), do=t(60))


# --- kľúč domu a pozastavenie -------------------------------------------------------------------------------------------------


@pytest.fixture
def lipa():
    """Dom bez vlastnej internetovej adresy, nikto v ňom nemá prístupový kľúč."""
    dom = Dom("lipa", "Adam", vlastna_adresa=False).pridaj_bez_kluca("Adam", "Beáta", "vlastnik", t(1))
    return dom.prijmi_spravu("Beáta", t(1)).pridaj_bez_kluca("Adam", "Cyril", "dospely", t(2))


def test_dom_bez_adresy_ma_ludi_s_klucom_domu(lipa):
    assert lipa.d.stav.adresa is None and {k.adresa for k in lipa.d.stav.kluce.values()} == {None}
    assert lipa.smie("Beáta", "clenovia") and lipa.smie("Cyril", "ovladat", "izba") and not lipa.smie("Cyril", "clenovia")
    assert cl.Domacnost(json.loads(json.dumps(lipa.d.listiny)), lipa.uzol, zaklad=lipa.d.zaklad).stav == lipa.d.stav
    zaznam, hlava = lipa.d.novy("skupina", t(3), skupina="nova"), lipa.d.hlava
    adam, cyril = lipa.tel["Adam"], lipa.tel["Cyril"]
    bez_zmeny(lipa, "pravo", cyril.potvrd(zaznam, hlava))
    bez_zmeny(lipa, "podpis", {**adam.potvrd(zaznam, hlava), "skupina": None})
    bez_zmeny(lipa, "podpis", adam.potvrd(zaznam, hlava, sig=cyril.potvrd(zaznam, hlava)["podpis"]["sig"]))
    bez_zmeny(lipa, "podpis", adam.potvrd(zaznam, hlava, klient="AAAA"))
    bez_zmeny(lipa, "kluc", KlucDomu(adam.osoba, "cudzí počítač", 0).potvrd(zaznam, hlava))
    kod = cl.podpis_kodom(zaznam, hlava, par("lipa kod"))                       # papierový kód nie je kľúč na zmeny
    bez_zmeny(lipa, "kluc", kod)
    lipa.d = lipa.d.prijmi(adam.potvrd(zaznam, hlava), t(3))
    assert lipa.d.stav.skupina


def test_kluc_domu_nema_adresu_a_pristupovy_ju_mat_musi(lipa, breza):
    domovy, pristupovy = lipa.tel["Adam"].kluc, breza.tel["Adam"].kluc
    assert cl.KLUC_ZARIADENIA(domovy) and cl.KLUC_ZARIADENIA(pristupovy)
    assert not cl.KLUC_ZARIADENIA({**domovy, "adresa": "lipa.example.com"})
    assert not cl.KLUC_ZARIADENIA({**pristupovy, "adresa": None})


def test_kluc_domu_zapise_len_spravca_a_len_raz(lipa):
    lipa.d = lipa.d.prijmi(lipa.clen("Adam", "Ema", "dieta", t(3), miestnosti=["izba"]), t(3))
    ema, novy = cislo("o_", "Ema"), KlucDomu(cislo("o_", "Ema"), "lipa", 7)
    bez_zmeny(lipa, "pravo", lipa.listina("Cyril", "kluc", t(3), osoba=ema, kluc=novy.kluc, kod=None))
    bez_zmeny(lipa, "clen", lipa.listina("Adam", "kluc", t(3), osoba=cislo("o_", "Hana"), kluc=novy.kluc, kod=None))
    lipa.urob("Adam", "kluc", t(3), osoba=ema, kluc=novy.kluc, kod=None)
    dalsi = KlucDomu(ema, "lipa", 8)
    bez_zmeny(lipa, "kluc", lipa.listina("Adam", "kluc", t(4), osoba=ema, kluc=dalsi.kluc, kod=None))
    bez_zmeny(lipa, "zakladatel", lipa.listina("Beáta", "kluc", t(4), osoba=cislo("o_", "Adam"), kluc=dalsi.kluc, kod=None))
    lipa.d = lipa.d.prijmi(lipa.clen("Adam", "Ema", "dieta", t(5), stav="zrusene"), t(5))
    assert lipa.d.kto_je(novy.kid, t(5)) is None
    lipa.d = lipa.d.prijmi(lipa.clen("Adam", "Ema", "dieta", t(6)), t(6))
    bez_zmeny(lipa, "kluc", lipa.listina("Adam", "kluc", t(6), osoba=ema, kluc=novy.kluc, kod=None))     # starý kľúč sa nevráti


def test_pristupovy_kluc_skonci_kluc_domu_a_vrati_ho_len_kod(lipa):
    """Dom dostal vlastnú adresu. Kto si pridá odtlačok prsta, za toho už počítač domu nekoná."""
    adam, stary, uzol_ = cislo("o_", "Adam"), lipa.tel["Adam"], lipa.uzol
    lipa.urob("Adam", "umiestnenie", t(3), uzol=uzol_, adresa="lipa.example.com")
    prst = Zariadenie(adam, "lipa.example.com")
    lipa.urob("Adam", "kluc", t(4), osoba=adam, kluc=prst.kluc, kod=None)
    assert [k.adresa for k in lipa.d.stav.kluce.values() if k.osoba == adam] == ["lipa.example.com"]
    bez_zmeny(lipa, "kluc", lipa.listina("Adam", "novy_kod", t(5), obnova=par("x").jwk["x"]))        # kľúčom domu už nič
    lipa.tel["Adam"] = prst
    novy = KlucDomu(adam, "lipa", 9)
    for kto in ("Adam", "Beáta"):
        bez_zmeny(lipa, "kluc" if kto == "Adam" else "zakladatel",
                  lipa.listina(kto, "kluc", t(5), osoba=adam, kluc=novy.kluc, kod=None))
    assert lipa.smie("Beáta", "clenovia") and lipa.d.kto_je(lipa.tel["Beáta"].kid, t(5))             # jej kľúč domu platí ďalej
    z = lipa.d.novy("obnova", t(6), osoba=adam, kluc=novy.kluc, obnova=par("lipa nový").jwk["x"])
    lipa.d = lipa.d.prijmi(cl.podpis_kodom(z, lipa.d.hlava, par("lipa kod")), t(6))
    lipa.tel["Adam"] = novy
    lipa.urob("Adam", "umiestnenie", t(7), uzol=uzol("nový počítač"), adresa=None)
    bez_zmeny(lipa, "kluc", stary.potvrd(lipa.d.novy("skupina", t(8), skupina="nova"), lipa.d.hlava))
    znova = {**z, "obnova": lipa.d.stav.obnova, "kedy": t(8)}
    odmietne("kod", lipa.d.prijmi, cl.podpis_kodom(znova, lipa.d.hlava, par("lipa nový")))


def test_cudzi_dom_overi_kluc_domu_rovnako(lipa, breza):
    """Skupina: najstarší dom má len kľúče domu, druhý prístupové. Listiny si overia navzájom."""
    sk = Domy(lipa, breza)
    assert sk.s.zlozenie() == [lipa.cislo, breza.cislo]
    kopia = cl.Domacnost(lipa.d.listiny)
    assert cl.Skupina(sk.cislo, [kopia, breza.d], sk.listiny).smie_vymenit(lipa.cislo, breza.cislo, "stav", None, t(200))
    odmietne("pravo", sk.s.prijmi, lipa.tel["Cyril"].potvrd(sk.s.novy(breza.cislo, t(110), "zrusene"), sk.s.hlava), t(110))


def test_pozastaveny_clen_nema_nijake_pravo_a_vrati_ho_len_spravca(breza):
    cyril, kid = cislo("o_", "Cyril"), breza.tel["Cyril"].kid
    bez_zmeny(breza, "pravo", breza.clen("Cyril", "Cyril", "dospely", t(3), stav="pozastavene"))
    breza.d = breza.d.prijmi(breza.clen("Beáta", "Cyril", "dospely", t(3), stav="pozastavene", prava={"plan": True}), t(3))
    assert not any(breza.smie("Cyril", p, kde) for p in cl.PRAVA for kde in (None, "izba", cl.LUDIA, cl.OPRAVY))
    assert breza.d.kto_je(kid, t(4)) is None and not breza.d.vidi_osobne(kid, cyril, t(4))
    assert breza.d.stav.clenovia[cyril].zaznam["prava"] == {"plan": True}       # záznam ostáva
    bez_zmeny(breza, "kluc", breza.clen("Cyril", "Cyril", "dospely", t(5)))      # sám sa nevráti
    bez_zmeny(breza, "kluc", breza.listina("Cyril", "polozka", t(5), polozka="pritomnost", zapnute=False, osoba=cyril))
    breza.d = breza.d.prijmi(breza.clen("Adam", "Cyril", "dospely", t(6)), t(6))
    assert breza.smie("Cyril", "ovladat", "izba") and breza.d.kto_je(kid, t(7)) == cyril       # kľúč mu ostal


def test_pozastaveny_spravca_nic_nepodpise_a_posledneho_pozastavit_nejde(breza):
    bez_zmeny(breza, "zakladatel", breza.clen("Beáta", "Adam", "vlastnik", t(3), stav="pozastavene"))
    breza.d = breza.d.prijmi(breza.clen("Adam", "Beáta", "vlastnik", t(3), stav="pozastavene"), t(3))
    assert breza.d.stav.spravcovia() == {cislo("o_", "Adam")} and breza.d.stav.treba_novy_kod
    for listina in (breza.clen("Beáta", "Cyril", "dospely", t(4), stav="zrusene"), breza.clen("Beáta", "Beáta", "vlastnik", t(4)),
                    breza.listina("Beáta", "skupina", t(4), skupina="nova")):
        bez_zmeny(breza, "kluc", listina)
    bez_zmeny(breza, "posledny", breza.clen("Adam", "Adam", "vlastnik", t(4), stav="pozastavene"))
    beata, tel = cislo("o_", "Beáta"), Zariadenie(cislo("o_", "Beáta"), breza.adresa)
    z = breza.d.novy("obnova", t(4), osoba=beata, kluc=tel.kluc, obnova=par("n").jwk["x"])
    bez_zmeny(breza, "clen", cl.podpis_kodom(z, breza.d.hlava, par("breza kod")))              # ani papierovým kódom
    breza.d = breza.d.prijmi(breza.clen("Adam", "Beáta", "vlastnik", t(5)), t(5))
    assert breza.smie("Beáta", "clenovia")                                       # správu už raz prijala


def test_listiny_jednej_zmeny_sa_posudia_pred_podpisom(lipa):
    adam, ema = cislo("o_", "Adam"), cislo("o_", "Ema")
    clen = ("clenstvo", {"osoba": ema, "uloha": "dieta", "kto": adam})
    kluc = ("kluc", {"osoba": ema, "kluc": KlucDomu(ema, "lipa", 5).kluc, "kod": None})
    rad = lipa.d.rad(adam, t(3), clen, kluc)
    assert [cl._druh(z) for z, _ in rad] == ["clenstvo", "kluc"] and rad[1][1] == cl.vyzva(*rad[0]).hex()
    for z, predosla in rad:
        lipa.d = lipa.d.prijmi(lipa.tel["Adam"].potvrd(z, predosla), t(4))
    assert ema in lipa.d.stav.clenovia
    odmietne("posledny", Dom("sama", "Adam", vlastna_adresa=False).d.rad, adam, t(3),
             ("clenstvo", {"osoba": adam, "uloha": "dospely", "kto": adam}))
    odmietne("pravo", lipa.d.rad, cislo("o_", "Hana"), t(5), clen)
    odmietne("cas", lipa.d.rad, adam, t(1), clen)


# --- sťahovanie --------------------------------------------------------------------------------------------------------------


def test_stahovanie_s_vlastnou_adresou_clenovia_nic_nerobia(breza):
    stary_uzol = breza.d
    bez_zmeny(breza, "pravo", breza.listina("Cyril", "umiestnenie", t(3), uzol=uzol("novy"), adresa=breza.adresa))
    zaznam = {**breza.d.novy("umiestnenie", t(3), uzol=uzol("novy"), adresa=breza.adresa), "cislo": 3}
    bez_zmeny(breza, "cislo", breza.tel["Adam"].potvrd(zaznam, breza.d.hlava))
    breza.urob("Adam", "umiestnenie", t(3), uzol=uzol("novy"), adresa=breza.adresa)
    novy = cl.Domacnost(breza.d.listiny, uzol("novy"), zaklad=breza.d.zaklad)
    cyril, kid = cislo("o_", "Cyril"), breza.tel["Cyril"].kid
    assert novy.smie(cyril, "ovladat", "izba", t(4)) and novy.kto_je(kid, t(4)) == cyril
    # Starý uzol sa vráti po výpadku: kým listinu nedostal, nevie o nej, potom prestane platiť.
    assert stary_uzol.smie(cyril, "ovladat", "izba", t(4))
    stary_uzol = stary_uzol.dobehni(novy.listiny)
    assert not stary_uzol.smie(cislo("o_", "Adam"), "vidiet", None, t(4)) and stary_uzol.kto_je(kid, t(4)) is None


def test_stahovanie_na_novu_adresu(breza):
    breza.urob("Adam", "umiestnenie", t(3), uzol=uzol("novy"), adresa="nova.example.com")
    breza.d = cl.Domacnost(breza.d.listiny, uzol("novy"))
    cyril, novy = breza.tel["Cyril"], Zariadenie(cislo("o_", "Cyril"), "nova.example.com")
    assert breza.d.kto_je(cyril.kid, t(4)) is None
    bez_zmeny(breza, "adresa", breza.clen("Adam", "Hana", "dospely", t(4)))        # stará adresa už nič nemení
    def pridaj(kedy):
        return breza.listina("Cyril", "kluc", kedy, osoba=cyril.osoba, kluc=novy.kluc, kod=None)
    bez_zmeny(breza, "adresa", pridaj(t(4, dni=30)))
    breza.d = breza.d.prijmi(pridaj(t(4)), t(4))                                    # len pridá nový kľúč
    assert breza.d.vidi_osobne(novy.kid, cyril.osoba, t(5))


def test_mrtvy_uzol_a_nova_adresa_ide_cez_kod(breza):
    tel = breza.tel["Adam"] = Zariadenie(cislo("o_", "Adam"), "nova.example.com")
    z = breza.d.novy("obnova", t(3), osoba=tel.osoba, kluc=tel.kluc, obnova=par("nový").jwk["x"])
    breza.d = breza.d.prijmi(cl.podpis_kodom(z, breza.d.hlava, par("breza kod")), t(3))
    bez_zmeny(breza, "adresa", breza.listina("Adam", "umiestnenie", t(4), uzol=uzol("novy"), adresa="ina.example.com"))
    breza.urob("Adam", "umiestnenie", t(4), uzol=uzol("novy"), adresa="nova.example.com")
    assert cl.Domacnost(breza.d.listiny, uzol("novy")).smie(tel.osoba, "dom", None, t(5))


# --- domáca skupina ------------------------------------------------------------------------------------------------------------


class Domy:
    """Skupina z pohľadu jedného domu: všetky reťaze, listiny skupiny a súhlasy."""

    def __init__(self, *domy):
        self.domy, prvy = {d.meno: d for d in domy}, domy[0]
        prvy.urob("Adam", "skupina", t(100), skupina="nova")
        self.cislo, self.listiny, self.suhlasy = prvy.d.stav.skupina[0], [], []
        for d in domy[1:]:
            self.pridaj(d, t(101))

    @property
    def s(self):
        return cl.Skupina(self.cislo, [d.d for d in self.domy.values()], self.listiny, self.suhlasy)

    def pridaj(self, dom, kedy, kto="Adam"):
        self.domy[dom.meno] = dom
        dom.urob(kto, "skupina", kedy, skupina=self.cislo)
        return self.zmen(dom, kedy)

    def zmen(self, dom, kedy, stav="plati", kto="Adam"):
        prvy = next(d for d in self.domy.values() if d.cislo == self.s.zlozenie()[0])
        listina = prvy.tel[kto].potvrd(self.s.novy(dom.cislo, kedy, stav), self.s.hlava)
        self.listiny = self.s.prijmi(listina, kedy).listiny
        return self

    def suhlas(self, kto, z, do, kedy, cislo_=1, stav="plati"):
        zaznam = {"druh": "moj_dom", "osoba": cislo("o_", kto), "z": z.cislo, "do": do.cislo, "cislo": cislo_,
                  "stav": stav, "kedy": kedy}
        self.suhlasy = list(self.s.s_suhlasom(z.tel[kto].potvrd(zaznam, None), kedy).suhlasy)
        return self

    def smie(self, z, do, polozka, kto=None, kedy=t(999)):
        return self.s.smie_vymenit(z.cislo, do.cislo, polozka, kto and cislo("o_", kto), kedy)


@pytest.fixture
def trojica():
    domy = [Dom(m, "Adam").pridaj("Adam", "Cyril", "dospely", t(1)) for m in ("breza", "buk")] + [Dom("dub", "Adam")]
    return (Domy(*domy), *domy)


def test_dom_v_skupine_vymiena_vsetko_okrem_hesiel(trojica):
    sk, breza, buk, dub = trojica
    assert sk.s.zlozenie() == [breza.cislo, buk.cislo, dub.cislo] and cl.SKUPINA(sk.cislo)
    assert all(sk.smie(breza, dub, p) for p in cl.SPOLOCNE - {"pritomnost"})
    assert not any(sk.smie(breza, dub, p) for p in cl.NEVYMIENA_SA) and not sk.smie(breza, breza, "stav")
    assert sk.smie(breza, dub, "pritomnost", "Cyril") and not sk.smie(breza, dub, "pritomnost")
    odmietne("polozka", sk.smie, breza, dub, "vsetko")


def test_stary_uzol_po_stahovani_uz_nic_neposle_ani_neprijme(trojica):
    sk, breza, buk, dub = trojica

    def smie(na_uzle, z, do):
        domy = [cl.Domacnost(d.d.listiny, na_uzle if d is breza else None) for d in (breza, buk, dub)]
        return cl.Skupina(sk.cislo, domy, sk.listiny, sk.suhlasy).smie_vymenit(z.cislo, do.cislo, "stav", None, t(999))
    stary, novy = breza.d.stav.uzol, uzol("novy")
    assert smie(stary, breza, dub) and smie(stary, dub, breza)
    breza.urob("Adam", "umiestnenie", t(201), uzol=novy, adresa=breza.d.stav.adresa)
    assert not smie(stary, breza, dub) and not smie(stary, dub, breza)
    assert smie(novy, breza, dub) and smie(novy, dub, breza)


def test_firma_s_tym_istym_spravcom_je_mimo_skupiny(trojica):
    sk, breza, *_ = trojica
    firma = Dom("firma", "Adam")
    sk.domy["firma"] = firma
    assert not sk.smie(breza, firma, "stav") and not sk.smie(firma, breza, "stav")
    odmietne("suhlas", sk.s.novy, firma.cislo, t(110))       # bez listiny firmy ju nepridá nikto
    firma.urob("Adam", "skupina", t(110), skupina=sk.cislo)
    assert not sk.smie(breza, firma, "stav")                 # a jej listina bez skupiny nestačí


def test_dom_je_najviac_v_jednej_skupine(trojica):
    sk, breza, buk, dub = trojica
    bez_zmeny(dub, "skupina", dub.listina("Adam", "skupina", t(110), skupina="nova"))
    dub.urob("Adam", "skupina", t(110), skupina=None)
    bez_zmeny(dub, "skupina", dub.listina("Adam", "skupina", t(111), skupina=None))
    odmietne("skupina", cl.Skupina, sk.cislo, [buk.d])       # bez zakladajúcej reťaze sa overiť nedá


def test_skupinu_meni_len_spravca_najstarsieho_domu(trojica):
    sk, breza, buk, dub = trojica
    lipa = Dom("lipa", "Hana")
    lipa.urob("Hana", "skupina", t(110), skupina=sk.cislo)
    sk.domy["lipa"] = lipa
    zaznam, hlava = sk.s.novy(lipa.cislo, t(110)), sk.s.hlava
    for tel in (breza.tel["Cyril"], lipa.tel["Hana"], buk.tel["Adam"]):
        odmietne("pravo", sk.s.prijmi, tel.potvrd(zaznam, hlava), t(110))
    dobra = breza.tel["Adam"].potvrd(zaznam, hlava)
    odmietne("podpis", sk.s.prijmi, {**dobra, "suhlas": hlava}, t(110))
    odmietne("cas", sk.s.prijmi, dobra, t(200))
    odmietne("cislo", sk.s.prijmi, breza.tel["Adam"].potvrd(zaznam, breza.d.hlava), t(110))
    odmietne("skupina", sk.s.prijmi, breza.listina("Adam", "novy_kod", t(110), obnova=par("x").jwk["x"]), t(110))
    s = sk.s.prijmi(dobra, t(110))
    assert s.zlozenie()[-1] == lipa.cislo and s.prijmi(dobra) is s


def test_odvolany_spravca_nepodpise_skupinu_so_starsim_casom(trojica):
    sk, breza, buk, dub = trojica
    breza.pridaj("Adam", "Beáta", "vlastnik", t(110))
    zaznam = sk.s.novy(dub.cislo, t(111), "zrusene")
    breza.d = breza.d.prijmi(breza.clen("Adam", "Beáta", "dospely", t(112)), t(112))
    listina = breza.tel["Beáta"].potvrd(zaznam, sk.s.hlava)
    odmietne("pravo", sk.s.prijmi, listina, t(113))


def test_polozka_vypnuta_jednou_stranou(trojica):
    sk, breza, buk, dub = trojica
    buk.urob("Adam", "polozka", t(110), polozka="merania", zapnute=False, osoba=None)
    assert not sk.smie(buk, breza, "merania") and not sk.smie(breza, buk, "merania")
    assert sk.smie(breza, dub, "merania") and sk.smie(breza, buk, "stav")
    buk.urob("Adam", "polozka", t(111), polozka="merania", zapnute=True, osoba=None)
    assert sk.smie(buk, breza, "merania")
    bez_zmeny(buk, "pravo", buk.listina("Cyril", "polozka", t(112), polozka="merania", zapnute=False, osoba=None))
    cyril = cislo("o_", "Cyril")
    bez_zmeny(buk, "pravo", buk.listina("Cyril", "polozka", t(112), polozka="merania", zapnute=False, osoba=cyril))
    bez_zmeny(buk, "pravo", buk.listina("Adam", "polozka", t(112), polozka="pritomnost", zapnute=False, osoba=cyril))
    buk.urob("Cyril", "polozka", t(112), polozka="pritomnost", zapnute=False, osoba=cyril)
    assert not sk.smie(buk, breza, "pritomnost", "Cyril") and sk.smie(buk, breza, "pritomnost", "Adam")
    buk.urob("Cyril", "polozka", t(113), polozka="pritomnost", zapnute=True, osoba=cyril)
    assert sk.smie(buk, breza, "pritomnost", "Cyril")


def test_osobne_veci_len_do_domov_cloveka(trojica):
    sk, breza, buk, dub = trojica
    assert not sk.smie(breza, buk, "kalendar", "Cyril")         # kým to sám nepotvrdil
    sk.suhlas("Cyril", breza, buk, t(110))
    assert not sk.smie(breza, buk, "kalendar", "Cyril")         # druhý dom ho ešte nepozná
    sk.suhlas("Cyril", buk, breza, t(110))
    assert all(sk.smie(a, b, p, "Cyril") for a, b in ((breza, buk), (buk, breza)) for p in cl.OSOBNE)
    sk.suhlas("Cyril", breza, dub, t(110))                       # v dube členom nie je
    assert not sk.smie(breza, dub, "kalendar", "Cyril") and not sk.smie(breza, buk, "kalendar")
    sk.suhlas("Cyril", breza, buk, t(111), 2).suhlas("Cyril", breza, buk, t(111), 2, "zrusene")
    assert not sk.smie(breza, buk, "kalendar", "Cyril")          # súhlas odvolal, pri rovnakom čísle platí zrušenie


def test_osobne_veci_spravca_nevylaka(trojica):
    """Správca si človeka pridá do svojho domu a vyrobí mu prístup. Druhý dom mu jeho veci aj tak nepošle."""
    sk, breza, buk, dub = trojica
    dub.pridaj("Adam", "Cyril", "dospely", t(110))
    breza.pozvi("Adam", "Cyril", t(110), "falošný")
    breza.tel["Cyril"], pravy = breza.tel["falošný"], breza.tel["Cyril"]
    odmietne("kluc", sk.suhlas, "Cyril", breza, dub, t(111))     # prístup od správcu osobné veci neotvorí
    zaznam = {"druh": "moj_dom", "osoba": cislo("o_", "Cyril"), "z": breza.cislo, "do": dub.cislo, "cislo": 1,
              "stav": "plati", "kedy": t(111)}
    odmietne("kluc", sk.s.s_suhlasom, breza.tel["Adam"].potvrd(zaznam, None), t(111))
    odmietne("podpis", sk.s.s_suhlasom, {**pravy.potvrd(zaznam, None), "do": buk.cislo}, t(111))
    odmietne("cas", sk.s.s_suhlasom, pravy.potvrd(zaznam, None), t(200))
    odmietne("suhlas", sk.s.s_suhlasom, breza.d.listiny[1])
    sk.suhlas("Cyril", dub, breza, t(111))
    assert not sk.smie(breza, dub, "kalendar", "Cyril")


def test_suhlas_skonci_s_clenstvom(trojica):
    sk, breza, buk, _ = trojica
    sk.suhlas("Cyril", breza, buk, t(110)).suhlas("Cyril", buk, breza, t(110))
    breza.d = breza.d.prijmi(breza.clen("Adam", "Cyril", "dospely", t(111), stav="zrusene"), t(111))
    assert not sk.smie(buk, breza, "oslovenie", "Cyril")
    breza.pridaj("Adam", "Cyril", "dospely", t(112))
    assert not sk.smie(buk, breza, "oslovenie", "Cyril")         # po návrate sa pýta znova


def test_odchod_zo_skupiny_a_novy_kluc(trojica):
    sk, breza, buk, dub = trojica
    znacky = [sk.s.znacka_kluca()]
    dub.urob("Adam", "skupina", t(110), skupina=None)            # dom odíde sám, ostatní nič nepodpisujú
    assert sk.s.zlozenie() == [breza.cislo, buk.cislo] and not sk.smie(breza, dub, "stav")
    znacky.append(sk.s.znacka_kluca())
    assert sk.s.vyraba_kluc({breza.cislo, buk.cislo, dub.cislo}) == breza.cislo
    assert sk.s.vyraba_kluc({buk.cislo, dub.cislo}) == buk.cislo and sk.s.vyraba_kluc({dub.cislo}) is None
    assert sk.s.zmazat_do() == {dub.cislo: t(110, dni=30)}
    dub.urob("Adam", "skupina", t(111), skupina=sk.cislo)
    assert not sk.smie(breza, dub, "stav")                       # vrátiť sa bez súhlasu skupiny nevie
    sk.zmen(dub, t(112))
    znacky.append(sk.s.znacka_kluca())
    assert sk.smie(breza, dub, "stav") and sk.s.zmazat_do() == {}
    sk.zmen(buk, t(113), "zrusene")                              # dom, ktorý odobrala skupina
    znacky.append(sk.s.znacka_kluca())
    assert sk.s.zmazat_do() == {buk.cislo: t(113, dni=30)} and len(set(znacky)) == 4


def test_skupina_prezije_odchod_zakladajuceho_domu(trojica):
    sk, breza, buk, dub = trojica
    breza.urob("Adam", "skupina", t(110), skupina=None)
    assert sk.s.zlozenie() == [buk.cislo, dub.cislo]
    sk.zmen(dub, t(111), "zrusene")                              # rozhoduje správca ďalšieho najstaršieho domu
    assert sk.s.zlozenie() == [buk.cislo]
    odmietne("pravo", sk.zmen, buk, t(112), "zrusene")           # posledný dom odíde sám


# --- oddelenie od siete a uloženie --------------------------------------------------------------------------------------------------


def test_listiny_nejdu_do_verejneho_dennika(breza):
    assert not set(cl.TVARY) & set(zapis.DRUHY)
    for listina in breza.d.listiny:
        with pytest.raises(proto.ChybaProtokolu):
            zapis.skontroluj_hlavicku(listina)
    for druh in cl.TVARY:
        with pytest.raises(proto.ChybaProtokolu):
            zapis.skontroluj_telo(druh, {})


def test_ulozenie_len_cez_rozhranie(breza):
    class Pamat:
        def __init__(self, listiny):
            self.l, self.padne = list(listiny), False

        def listiny(self, domacnost):
            return self.l

        def zapis(self, domacnost, poradie, listina, predosla):
            if self.padne or cl.id_listiny(self.l[poradie - 1]) != predosla:
                raise ChybaSiete("cislo", "Zapísal niekto iný.")
            self.l[poradie:] = [listina]
    pamat = Pamat(breza.d.listiny)
    udelenie = breza.clen("Adam", "Cyril", "dospely", t(3), prava={"plan": True})
    zrusenie = breza.clen("Beáta", "Cyril", "dospely", t(3), stav="zrusene")
    d = cl.prijmi_a_uloz(pamat, breza.d, udelenie, t(3))
    d = cl.prijmi_a_uloz(pamat, d, zrusenie, t(3))              # vytlačené udelenie z úložiska zmizne
    pamat.padne = True
    assert cl.prijmi_a_uloz(pamat, d, zrusenie, t(3)).hlava == d.hlava     # známa sa nezapisuje
    assert cl.Domacnost(pamat.listiny(d.cislo)).hlava == d.hlava
    dalsia = breza.tel["Adam"].potvrd(d.novy("novy_kod", t(4), obnova=par("x").jwk["x"]), d.hlava)
    odmietne("cislo", cl.prijmi_a_uloz, pamat, d, dalsia, t(4))


def test_uzol_kde_domacnost_nebezi_listiny_neprijima(breza):
    class Pamat:
        zapisane = 0

        def zapis(self, *_):
            self.zapisane += 1
    pamat, novy = Pamat(), cl.Domacnost(breza.d.listiny, uzol("novy"))
    clen = breza.clen("Adam", "Hana", "dospely", t(3))
    odmietne("uzol", cl.prijmi_a_uloz, pamat, novy, clen, t(3))
    presun = breza.listina("Adam", "umiestnenie", t(3), uzol=uzol("novy"), adresa=breza.adresa)
    stary = cl.prijmi_a_uloz(pamat, breza.d, presun, t(3))      # potvrdiť sa dá na starom aj na novom uzle
    novy = cl.prijmi_a_uloz(pamat, novy, presun, t(3))
    breza.d = novy
    clen = breza.clen("Adam", "Hana", "dospely", t(4))
    odmietne("uzol", cl.prijmi_a_uloz, pamat, stary, clen, t(4))
    assert cl.prijmi_a_uloz(pamat, novy, clen, t(4)).stav.cislo == 3 and pamat.zapisane == 3
