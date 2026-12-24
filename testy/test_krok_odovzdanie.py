"""Krok 13-odovzdanie: doklad, časovače, podpísané vydanie, skúška s človekom a cudzie kľúče. Stroje sú vymyslené."""
import base64
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from html.parser import HTMLParser
from pathlib import Path

import pytest

from rd import aktualizacia as A
from rd import kroky as K
from rd import odovzdanie as O
from rd import vydanie
from rd.kroky import Zistenie
from rd.kroky import k13_odovzdanie as k13
from rd.stroj import ChybaPrikazu, Nasucho
from testy.test_aktualizacia import ZACIATOK, Dom, kluc  # noqa: F401  kluc je fixture
from testy.test_zaloha import CISLA, FalosnyProxmox

REPO = Path(__file__).resolve().parents[1]
DEN = 86400
ZAL = {"ulozisko": "zalohy", "cas": "03:30", "drz": {"denne": 7, "tyzdenne": 4, "mesacne": 3}}


def vzor(meno):
    return json.loads((REPO / "domacnost-vzor" / f"{meno}.json").read_text(encoding="utf-8"))


def moduly(**zapnute):
    """Skutočné moduly vydania; čo nie je uvedené, je zapnuté."""
    m = [json.loads(c.read_text(encoding="utf-8")) for c in sorted((REPO / "jadro/moduly").glob("*/modul.json"))]
    return [{"id": x["id"], "nazov": x["nazov"], "popis": x["popis"], "zapnuty": zapnute.get(x["id"], True)} for x in m]


class Pocitac(FalosnyProxmox):
    """Proxmox z testov záloh, k tomu časovače a súbory s kľúčmi."""

    def __init__(self):
        super().__init__()
        self.subory[f"{A.KOREN}/bin/domov"] = b""
        self.casovace = {}

    def _systemctl(self, cmd):
        co, meno = cmd[1], cmd[-1]
        if co in ("is-active", "is-enabled"):
            return 0, self.casovace.get((co, meno), "inactive") + "\n", ""
        if co in ("enable", "restart"):
            assert f"/etc/systemd/system/{meno}" in self.subory
            self.casovace[("is-enabled", meno) if co == "enable" else ("is-active", meno)] = \
                "enabled" if co == "enable" else "active"
        return 0, "", ""

    def _test(self, cmd):
        return (0 if cmd[2] in self.subory else 1), "", ""

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        self.volania.append(["zapis", cesta])
        self.subory[cesta] = obsah if isinstance(obsah, bytes) else obsah.encode()


class Mozog(Pocitac):
    meno = "mozog"

    def __init__(self):
        super().__init__()
        self.ucty, self.moduly, self.stranka = "Účty AI: Mistral, Anthropic", moduly(), {"ok": True}
        self.subory = {f"{k13.PROFIL}/{m}.json": json.dumps(vzor(m)).encode() for m in ("domacnost", "roly", "miestnosti")}
        self.subory[k13.POTVRDENIE] = b"{}"

    def profil(self, **zmeny):
        self.subory[f"{k13.PROFIL}/domacnost.json"] = json.dumps({**vzor("domacnost"), **zmeny}).encode()

    def citaj(self, cesta):                          # v kontajneri chýbajúci súbor hlási `cat`
        if cesta not in self.subory:
            raise ChybaPrikazu(f"cat: {cesta}")
        return self.subory[cesta]

    def _vysledok(self, cmd):
        if cmd[0] == k13.MODULY:
            return 0, json.dumps(self.moduly), ""
        if cmd[0] == k13.BRANA:
            return 0, self.ucty + "\n", ""
        if cmd[0] == k13.POMOC:
            return 0, json.dumps([{"id": "pomoc", "co": "Stránka.", "rada": "Oprava.", **self.stranka}]), ""
        return super()._vysledok(cmd)


class PredoslyKrok:
    def __init__(self, id_, *zistenia):
        self.id, self.zavisi, self.zistenia = id_, (), zistenia

    def over(self, k):
        if isinstance(self.zistenia[0], Exception):
            raise self.zistenia[0]
        return list(self.zistenia)


DOBRE = Zistenie(True, "V poriadku.")


class Domacnost:
    def __init__(self):
        self.h, self.mozog, self.t, self.hlasenia = Pocitac(), Mozog(), ZACIATOK, []
        self.predosle = {i: PredoslyKrok(i, DOBRE) for i in ("01-stroje", "09-moduly", "11-kanal", "12-zalohy")}
        self.k = K.Kontext({"hostitel": self.h, "ha": None, "mozog": self.mozog, "agenti": None}, {"zalohy": None}, None,
                           self.hlasenia.append)
        self.krok = k13.Odovzdanie(cas=lambda: self.t, miestny=time.gmtime,
                                   kroky=lambda: dict(self.predosle, **{self.krok.id: self.krok}))

    def sprav(self):
        self.krok.sprav(self.k)
        return self.doklad()

    def doklad(self):
        return self.h.subory[k13.DOKLAD_MD].decode()

    def over(self):
        return K.over_krok(self.krok, self.k)

    def zle(self):
        return [z.co for z in self.over() if not z.ok]

    def skus(self, *veci):
        for v in veci:
            assert self.krok.skus_s_clovekom(self.k, v, "ano")[0] == 0


@pytest.fixture
def dom(tmp_path, monkeypatch):
    (tmp_path / "opt").mkdir()
    (tmp_path / "opt" / "VERZIA").write_text("2027.1.0\n")
    for meno, cesta in (("KOREN", "opt"), ("NASTAVENIE_SUBOR", "etc/aktualizacie.json"),
                        ("STAV_SUBOR", "var/aktualizacie.json"), ("ZAMOK", "zamok")):
        monkeypatch.setattr(A, meno, str(tmp_path / cesta))
    return Domacnost()


# --- celý krok ------------------------------------------------------------------------------

def test_krok_sa_da_dokoncit_a_druhy_beh_nic_neprepise(dom):
    dom.sprav()
    assert dom.zle() == ["Skúška s človekom nie je hotová, overené sú 0 z 3 vecí."]
    dom.skus("povel", "bez-internetu", "zhasni")
    assert dom.zle() == []
    dom.h.volania.clear(), dom.mozog.volania.clear()
    dom.sprav()
    assert dom.h.zmeny() == [] and dom.mozog.zmeny() == [[k13.POMOC, "nastav"]]
    assert not [v for v in dom.h.volania + dom.mozog.volania if v[0] == "zapis"]


def test_casovace_su_z_vydania_a_vypnuty_je_chyba(dom):
    dom.sprav()
    for meno in k13.CASOVACE:
        for druh in ("service", "timer"):
            v_repo = REPO / "instalacia/hostitel/systemd" / f"{meno}.{druh}"
            assert dom.h.subory[f"/etc/systemd/system/{meno}.{druh}"] == v_repo.read_bytes()
    dom.h.casovace["is-active", "redimo-domov-kontrola.timer"] = "inactive"
    assert "Časovač nočnej kontroly nebeží." in dom.zle()
    dom.sprav()
    assert "Časovač nočnej kontroly nebeží." not in dom.zle()


def test_bez_programu_v_opt_sa_casovace_nezapnu(dom):
    del dom.h.subory[f"{A.KOREN}/bin/domov"]
    with pytest.raises(ChybaPrikazu, match="Skopírujte tam celý priečinok"):
        dom.krok.sprav(dom.k)
    assert dom.h.casovace == {} and k13.DOKLAD_MD not in dom.h.subory


def test_predosly_krok_blokuje_zaloha_a_kanal_nie(dom):
    dom.sprav()
    stara = Zistenie(False, "Skúška obnovy je staršia než 90 dní.", "Spustite bin/domov skus-obnovu.")
    dom.predosle["12-zalohy"] = PredoslyKrok("12-zalohy", DOBRE, stara)
    dom.predosle["11-kanal"] = PredoslyKrok("11-kanal", ChybaPrikazu("Kanál mlčí."))
    dom.skus("povel", "bez-internetu", "zhasni")
    z = dom.over()
    assert all(x.ok for x in z)
    assert k13.NEDOKONCENE + "Skúška obnovy je staršia než 90 dní. Spustite bin/domov skus-obnovu." in [x.co for x in z]
    assert k13.NEDOKONCENE + "Kanál mlčí." in [x.co for x in z]
    dom.predosle["01-stroje"] = PredoslyKrok("01-stroje", Zistenie(False, "Stroj nebeží.", "Zapnite ho."))
    zle = [x for x in dom.over() if not x.ok]
    assert [(x.co, x.rada) for x in zle] == [("Krok 01-stroje nie je v poriadku: Stroj nebeží.", "Zapnite ho.")]


def test_nepotvrdeny_kod_trezora_a_stranka_v_home_assistante(dom):
    dom.sprav()
    del dom.mozog.subory[k13.POTVRDENIE]
    dom.mozog.stranka = {"ok": False, "co": "Doklad na stránke je starý."}
    zle = dom.zle()
    assert "Človek ešte nepotvrdil, že má odložený obnovovací kód trezora." in zle and "Doklad na stránke je starý." in zle


def test_bez_stroja_mozog_kontrola_neskonci_vynimkou(dom):
    dom.k.stroje["mozog"] = None
    assert any("Stroj mozog nie je zapojený" in co for co in dom.zle())


def test_nasucho_nic_nezmeni(dom):
    k = K.nasucho(dom.k)
    dom.krok.sprav(k)
    assert dom.h.zmeny() == [] and dom.mozog.zmeny() == [] and k13.DOKLAD_MD not in dom.h.subory
    h = k.stroje["hostitel"]
    assert isinstance(h, Nasucho) and any(z.get("zapis") == k13.DOKLAD_HTML for z in h.zaznam)


# --- doklad ------------------------------------------------------------------------------------

def test_doklad_zostarne_ked_sa_domacnost_zmeni(dom):
    dom.sprav()
    veta = "Doklad o odovzdaní chýba alebo nezodpovedá dnešnému stavu domácnosti."
    assert veta not in dom.zle()
    dom.mozog.moduly = moduly(svetla=False)
    assert veta in dom.zle()
    dom.sprav()
    assert veta not in dom.zle()
    assert "Svetlá: Rozumie vetám" in dom.doklad() and "bin/domov modul zapni svetla" in dom.doklad()


def test_doklad_hovori_o_ai_poskytovateloch_a_hlasicoch(dom):
    text = dom.sprav()
    assert "Kardea je umelá inteligencia. Môže sa mýliť" in text
    assert "účet vašej domácnosti u poskytovateľa umelej inteligencie: Mistral. Keď neodpovie, skúsi sa Anthropic." in text
    assert "aj vaša reč" in text and "nenahrádza hlásič dymu, plynu ani oxidu uhoľnatého" in text
    dom.mozog.ucty = "Účty AI: Anthropic. Pamäť čaká na účet Mistral, s iným by sa musela celá prepočítať"
    text = dom.sprav()
    assert "inteligencie: Anthropic." in text and "Mistral" not in text and "aj vaša reč" not in text
    dom.mozog.ucty = "Účty AI: žiadny"
    assert "Voľný rozhovor je vypnutý" in dom.sprav()
    dom.mozog.ucty = ""
    with pytest.raises(ChybaPrikazu, match="05-ucty"):
        dom.sprav()


def test_kto_prepisuje_rec_sedi_s_branou_modelov():
    cesta = REPO / "jadro/kardea/bin/kardea_brana_config.py"
    spec = importlib.util.spec_from_file_location("brana_pre_test", cesta)
    brana = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(brana)
    assert {meno for meno, m in brana.POSKYTOVATELIA.values() if "kardea-stt" in m} == set(O.S_PREPISOM)


def test_moduly_najviac_pat_viet_a_len_bezpodmienecne_povely(dom):
    text = dom.sprav()
    for m in moduly():
        navod = (REPO / "jadro/moduly" / m["id"] / "NAVOD.md").read_text(encoding="utf-8")
        assert 1 <= len(O.vety_modulu(navod)) <= O.MAX_VIET and " ".join(O.vety_modulu(navod)) in text
        assert O.povely_modulu(navod)
    assert "„Zapni tichý režim.“" in text and "„Zhasni všetky svetlá.“" in text
    assert "Odomkni predné dvere" not in text                  # platí len s povolením, doklad ho nesľubuje
    chyba = text.split("V nastavení máte zapnuté aj toto: ")[1].split(". ")[0]        # čo profil chce a vydanie ešte nemá
    assert "budík" not in chyba and "Táto verzia to ešte nemá." in text


def test_o_co_smie_hlas_poziadat_a_kto_potvrdzuje(dom):
    text = dom.sprav()
    assert "O toto hlas požiadať nesmie" in text and "Potvrdiť" not in text
    dom.mozog.profil(citlive={"zamky": True, "brany": True, "ohrev": True, "kamery": True, "potvrdzuju": ["peter", "ema"]})
    text = dom.sprav()
    povolene, zakazane = text.split("O toto hlas požiadať nesmie")
    assert "- odomknúť zámok\n- otvoriť bránu, garáž alebo dvere na motor\n- zapnúť bojler" in povolene
    assert "Potvrdiť to môže v telefóne: Jana a Peter." in povolene and "V nastavení nemá telefón: Ema." in povolene
    assert "Bez potvrdenia ide zamknúť a vypnúť bojler, kotol alebo saunu." in povolene      # bránu bez ochrany nie
    assert "vypnúť alarm" in zakazane and "otvoriť vodu" in zakazane and "tlačidlom" not in text
    dom.mozog.profil(citlive={"brany": True, "brany_s_ochranou": ["cover.vzor_brana"]})
    assert "Bez potvrdenia ide zatvoriť bránu, ktorá sa pred prekážkou sama zastaví." in dom.sprav()
    dom.mozog.subory[f"{k13.PROFIL}/roly.json"] = json.dumps({"potvrdenie.tlacidlo": "event.vzor_tlacidlo"}).encode()
    assert "tlačidlom vnútri domu" in dom.sprav()


def test_ked_nema_kto_potvrdit_doklad_to_povie(dom):
    osoby = [{**vzor("domacnost")["osoby"][0], "pritomnost": None}]
    dom.mozog.profil(osoby=osoby, citlive={"zamky": True})
    assert "Zatiaľ to nemá kto potvrdiť, preto dom žiadosť neprijme." in dom.sprav()
    assert "potvrdenie" not in dom.krok.skus_s_clovekom(dom.k)[1]["navrh"][2]["id"]


def test_zalohy_v_doklade_hovoria_len_co_je_overene(dom):
    assert "Domácnosť sa zatiaľ nezálohuje." in dom.sprav()
    dom.k.nastavenie["zalohy"] = ZAL
    text = dom.sprav()
    assert "Denná záloha ešte nie je zapnutá" in text and "Obnova zo zálohy ešte nebola vyskúšaná." in text
    from rd.kroky import k12_zalohy as k12
    dom.h.ulohy = [{"id": "x", **k12.zelana_uloha(ZAL, CISLA)}]
    dom.h.subory[k13.zaloha.STAV_SUBOR] = json.dumps({"skuska": {"cas": ZACIATOK, "ok": True}}).encode()
    text = dom.sprav()
    assert "zálohuje sa každý deň o 03:30" in text.replace("sa zálohuje", "zálohuje sa")
    assert "naposledy vyskúšaná 5. 2. 2027 a prešla" in text and "prihlásenie k miestu" in text
    dom.h.subory[k13.zaloha.STAV_SUBOR] = json.dumps({"skuska": {"cas": ZACIATOK, "ok": False}}).encode()
    assert "skúška obnovy 5. 2. 2027 neprešla" in dom.sprav()


def test_aktualizacie_v_doklade(dom):
    assert "sama neaktualizuje" in dom.sprav()
    A._zapis_json(A.NASTAVENIE_SUBOR, {"adresa": "https://example.com/", "funkcne": False})
    dom.h.zlyhaj["df"] = "zoznam vydaní tu netreba"
    text = dom.sprav()
    assert "Bezpečnostné opravy sa inštalujú samy. Bežné aktualizácie sú vypnuté." in text
    for prikaz in ("odlozit 7", "funkcne vypnut", "bezpecnostne vypnut"):
        assert f"`bin/domov aktualizacie {prikaz}`" in text


def test_podpora_v_doklade(dom, monkeypatch):
    assert "Spojenie s podporou Redima táto verzia ešte nemá." in dom.sprav()
    monkeypatch.setattr(k13, "kluce_redima", lambda: {"a": {}})
    assert "bin/domov modul zapni kanal" in dom.sprav()
    dom.mozog.profil(moduly={**vzor("domacnost")["moduly"], "kanal": True})
    assert "až keď ju schválite" in dom.sprav()


class Citac(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.znacky, self.otvorene = [], []
        self.feed(text)
        assert self.otvorene == []

    def handle_starttag(self, tag, attrs):
        self.znacky.append((tag, dict(attrs)))
        if tag not in ("meta",):
            self.otvorene.append(tag)

    def handle_endtag(self, tag):
        assert self.otvorene.pop() == tag


def kontrast(a, b):
    def jas(farba):
        c = [int(farba[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    svetla, tmava = sorted((jas(a), jas(b)), reverse=True)
    return (svetla + 0.05) / (tmava + 0.05)


def test_html_je_jeden_pristupny_subor_bez_vonkajsich_zdrojov(dom):
    dom.sprav()
    assert "počúva Kardea," in dom.h.subory[k13.KARTICKA_HTML].decode()
    for text in (dom.h.subory[k13.DOKLAD_HTML].decode(), (REPO / "docs/karticka.html").read_text(encoding="utf-8")):
        znacky = Citac(text).znacky
        mena = [z for z, _ in znacky]
        assert ("html", {"lang": "sk"}) in znacky and mena.count("h1") == mena.count("main") == mena.count("title") == 1
        assert any(a.get("name") == "viewport" and "maximum-scale" not in a["content"] for _, a in znacky)
        assert not {"script", "link", "img", "iframe"} & set(mena) and not re.search(r"https?:|url\(|@import", text)
        assert not any({"src", "href", "style"} & set(a) for _, a in znacky)
        assert "#0d6ba0" in text and "#12b0c4" in text
        assert not re.search(r"[^-]color: #12b0c4", text)         # svetlá farba na text nestačí, je len na čiarach
    assert kontrast("#0d6ba0", "#ffffff") >= 4.5 and kontrast("#1b2a33", "#eef7fa") >= 4.5


def test_mena_z_profilu_nic_nevykonaju(dom):
    p = vzor("domacnost")
    p["osoby"][0]["meno"] = "Jana <script>{{ states }}</script> `x`"
    p["citlive"]["zamky"] = True
    dom.mozog.profil(**p)
    md = dom.sprav()
    h = dom.h.subory[k13.DOKLAD_HTML].decode()
    assert "{{" not in md and "<script" not in md + h and "Jana script states /script x" in md


def test_karticka_nesuba_co_nie_je_overene():
    text = (REPO / "docs/karticka.html").read_text(encoding="utf-8")
    assert "V tejto miestnosti počúva Kardea, hlasová asistentka s umelou inteligenciou." in text
    assert "Ozve sa po oslovení." in text and "size: A6" in text and "Mikrofón" not in text


# --- skúška s človekom ------------------------------------------------------------------------------

def test_navrh_skusky_podla_modulov(dom):
    kod, u = dom.krok.skus_s_clovekom(dom.k)
    assert kod == 3 and [v["id"] for v in u["navrh"]] == ["povel", "bez-internetu", "budik"]
    assert "„Zapni svetlo v obývačke.“" in u["navrh"][0]["co"] and "napíšte:" in u["navrh"][1]["co"]
    dom.mozog.profil(citlive={"alarm": True})
    u = dom.krok.skus_s_clovekom(dom.k)[1]
    assert [v["id"] for v in u["navrh"]] == ["povel", "bez-internetu", "budik"]
    assert u["nahradne"][0]["id"] == "potvrdenie" and "„Vypni alarm.“" in u["nahradne"][0]["co"]
    dom.mozog.moduly = moduly(hlas=False, svetla=False)
    assert len(dom.krok.skus_s_clovekom(dom.k)[1]["navrh"]) == 3


def test_vysledky_skusky_sa_viazu_na_vec_a_tri_ano_stacia(dom):
    dom.sprav()
    dom.skus("povel", "zhasni")
    dom.krok.skus_s_clovekom(dom.k, "bez-internetu", "nie", "svetlo ostalo tmavé")
    zapisane = json.loads(dom.h.subory[k13.VYSLEDKY])["skuska"]
    assert zapisane["bez-internetu"] == {"vysledok": "nie", "poznamka": "svetlo ostalo tmavé", "cas": int(ZACIATOK)}
    z = next(z for z in dom.over() if "Skúška s človekom" in z.co)
    assert not z.ok and "2 z 3" in z.co and "Nefungovalo: bez-internetu." in z.rada
    dom.skus("povel")                                       # tá istá vec sa neráta dvakrát
    assert dom.krok.skus_s_clovekom(dom.k)[0] == 3
    dom.skus("bez-internetu")
    assert dom.krok.skus_s_clovekom(dom.k)[0] == 0
    dom.mozog.moduly = moduly(svetla=False)                 # neskoršia zmena modulov skúšku nezruší
    dom.sprav()
    assert dom.zle() == []


def test_neznama_vec_a_poskodene_vysledky_sa_neprepisu(dom):
    assert dom.krok.skus_s_clovekom(dom.k, "nieco", "ano")[0] == 2 and k13.VYSLEDKY not in dom.h.subory
    dom.h.subory[k13.VYSLEDKY] = b"{pokazene"
    with pytest.raises(ChybaPrikazu, match="nedá prečítať"):
        dom.krok.skus_s_clovekom(dom.k, "povel", "ano")
    assert dom.h.subory[k13.VYSLEDKY] == b"{pokazene" and any("nedá prečítať" in co for co in dom.zle())


# --- prístup agenta ------------------------------------------------------------------------------------

def verejny(meno):
    return base64.b64encode(bytes(3) + meno.encode() * 6).decode()


def test_cudzie_kluce_sa_ukazu_a_nic_sa_nezmaze(dom):
    dom.sprav()

    def pristup():
        return dom.krok._over_pristup(dom.k)[0]
    assert "nemá povolený žiadny cudzí kľúč" in pristup().co
    vlastny, agent = verejny("pve"), verejny("agent")
    dom.h.subory["/root/.ssh/id_rsa.pub"] = f"ssh-rsa {vlastny} root@vzor\n".encode()
    riadky = (f"# poznámka\nssh-rsa {vlastny} root@vzor\nfrom=\"192.0.2.7\" ssh-ed25519 {agent} agent notebook\n"
              "nezrozumiteľné\n")
    dom.h.subory[k13.AUTORIZOVANE[0]] = riadky.encode()
    z = pristup()
    assert z.ok and "„agent notebook“ (SHA256:" in z.co and "root@vzor" not in z.co and "nečitateľný riadok" in z.co
    assert dom.h.subory[k13.AUTORIZOVANE[0]] == riadky.encode()
    assert "nano /root/.ssh/authorized_keys" in "\n".join(dom.hlasenia) and "nano /root/.ssh/authorized_keys" in dom.doklad()


def test_necitatelny_subor_s_klucmi_nie_je_dokaz(dom, monkeypatch):
    povodne = dom.h.citaj

    def citaj(cesta):
        if cesta in k13.AUTORIZOVANE:
            raise PermissionError(cesta)
        return povodne(cesta)
    monkeypatch.setattr(dom.h, "citaj", citaj)
    assert "Nedá sa overiť" in dom.krok._over_pristup(dom.k)[0].co


# --- podpísané vydanie ------------------------------------------------------------------------------------

@pytest.fixture
def redimo(tmp_path, monkeypatch, kluc):  # noqa: F811
    for meno, cesta in (("KOREN", "opt"), ("NASTAVENIE_SUBOR", "etc/a.json"), ("STAV_SUBOR", "var/a.json"),
                        ("ZAMOK", "zamok")):
        monkeypatch.setattr(A, meno, str(tmp_path / cesta))
    monkeypatch.setattr(A, "KLUCE", str(kluc / "verejne"))
    return Dom(tmp_path, kluc)


def zapni(d):
    return k13.zapni_vydanie(d.a().k, lambda: d.t)


def test_instalacia_z_gitu_prejde_na_podpisane_vydanie_tej_istej_verzie(redimo):
    redimo.vydaj("2027.1.0", najstarsia="2026.1.0")
    redimo.vydaj("2027.2.0")                                 # novšie si nechá na riadnu aktualizáciu
    assert zapni(redimo) == "Domácnosť beží z podpísaného vydania 2027.1.0."
    assert vydanie.aktualna(A.KOREN) == "2027.1.0" and (redimo.koren / "2027.1.0" / "VERZIA").is_file()
    volani = len(redimo.h.volania)
    assert zapni(redimo) == "" and len(redimo.h.volania) == volani
    a = redimo.a()
    assert a._predosla() is None                             # niet sa kam vrátiť, `vrat` nesmie nič predstierať
    vydanie._zapis_text(vydanie._znacka(A.KOREN, "2027.2.0"), "a")
    (redimo.koren / "2027.2.0").mkdir()
    a._zapni("2027.2.0")
    assert a._predosla() == "2027.1.0"


def test_pozmenene_ani_chybajuce_vydanie_sa_nezapne(redimo):
    redimo.vydaj("2027.2.0")
    assert "nie je v zozname vydaní" in zapni(redimo)
    redimo.vydaj("2027.1.0", najstarsia="2026.1.0")
    archiv = redimo.web / "2027.1.0" / "redimo-domov-2027.1.0.tar.gz"
    archiv.write_bytes(archiv.read_bytes()[:-1] + b"x")
    with pytest.raises(vydanie.ChybaVydania, match="Odtlačok archívu"):
        zapni(redimo)
    assert vydanie.aktualna(A.KOREN) is None and not (redimo.koren / "2027.1.0").exists()


def stroje():
    """Vstup pre bin/domov cez REDIMO_DOMOV_STROJE."""
    return dict(hostitel=Pocitac(), ha=None, mozog=Mozog(), agenti=None)


def domov(*volby):
    env = dict(os.environ, REDIMO_DOMOV_STROJE="testy.test_krok_odovzdanie")
    return subprocess.run([sys.executable, str(REPO / "bin/domov"), *volby], capture_output=True, text=True, cwd=REPO,
                          env=env, timeout=60)


def test_prikaz_skus_s_clovekom():
    r = domov("skus-s-clovekom", "--json")
    assert r.returncode == 3 and [v["id"] for v in json.loads(r.stdout)["navrh"]] == ["povel", "bez-internetu", "budik"]
    r = domov("skus-s-clovekom", "povel", "nie", "svetlo", "nesvieti")
    assert r.returncode == 0 and "Výsledok „povel“ je zapísaný." in r.stdout
    zle = ("skus-s-clovekom", "povel"), ("skus-s-clovekom", "x", "ano"), ("over", "00-pripravenost", "--samo")
    assert [domov(*v).returncode for v in zle] == [2, 2, 2]


def test_nedostupne_vydanie_krok_nezastavi_a_kontrola_to_povie(dom):
    A._zapis_json(A.NASTAVENIE_SUBOR, {"adresa": "https://example.com/"})
    dom.h.zlyhaj["df"] = "sieť nejde"
    dom.sprav()
    assert any("nepodarilo zapnúť" in m and "beží ďalej" in m for m in dom.hlasenia)
    assert any(z.ok and "podpísané vydanie ešte nie je zapnuté" in z.co for z in dom.over())
