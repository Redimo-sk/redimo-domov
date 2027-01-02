"""Krok 13-odovzdanie: doklad, časovače, podpísané vydanie, skúška s človekom a cudzie kľúče. Stroje sú vymyslené."""
import base64
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import time
from fnmatch import fnmatch
from html.parser import HTMLParser
from pathlib import Path

import pytest

from rd import aktualizacia as A
from rd import kroky as K
from rd import licencie
from rd import odovzdanie as O
from rd import pristup as P
from rd import vydanie
from rd.kroky import Zistenie
from rd.kroky import k13_odovzdanie as k13
from rd.stroj import ChybaPrikazu, Nasucho
from testy.test_aktualizacia import ZACIATOK, Dom, kluc  # noqa: F401  kluc je fixture
from testy.test_kroky import _spustac
from testy.test_zaloha import CISLA, FalosnyProxmox

REPO = Path(__file__).resolve().parents[1]
DEN = 86400
KLUCE_ROOT = ("/root/.ssh/authorized_keys", "/root/.ssh/authorized_keys2")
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
        self.casovace, self.odkazy, self.ucty = {}, set(), [{"userid": "root@pam", "enable": 1, "expire": 0}]
        self.nastavenie_ssh = (0, "port 22\nauthorizedkeysfile .ssh/authorized_keys .ssh/authorized_keys2\n", "")
        self.passwd = ["root:x:0:0:root:/root:/bin/bash", "daemon:x:1:1::/usr/sbin:/usr/sbin/nologin"]
        self.skupiny, self.vypnute, self.sudo = "sudo:x:27:", {}, None       # sudo: None nie je, inak koho pozná a čo povie
        self.sukromne = {}                                                   # súkromný kľúč -> jeho verejná časť

    def _systemctl(self, cmd):
        co, meno = cmd[1], cmd[-1]
        if co in ("is-active", "is-enabled"):
            return 0, self.casovace.get((co, meno), "inactive") + "\n", ""
        if co in ("enable", "restart"):
            assert f"/etc/systemd/system/{meno}" in self.subory
            self.casovace[("is-enabled", meno) if co == "enable" else ("is-active", meno)] = \
                "enabled" if co == "enable" else "active"
        return 0, "", ""

    def _sshd(self, cmd):
        return self.nastavenie_ssh

    def _ssh_keygen(self, cmd):
        verejna = self.sukromne.get(cmd[-1])
        return (0, verejna, "") if verejna else (255, "", f"{cmd[-1]}: No such file or directory")

    def _find(self, cmd):
        v_priecinku = {c: c.rpartition("/")[2] for c in self.subory if c.rpartition("/")[0] == cmd[1]}
        return 0, "\n".join(c for c, meno in v_priecinku.items() if fnmatch(meno, cmd[-1])), ""

    def _getent(self, cmd):
        mena = [r.split(":")[0] for r in self.passwd]
        return {"passwd": (0, "\n".join(self.passwd), ""), "group": (2, self.skupiny, ""),
                "shadow": (0, "\n".join(f"{m}:!:20000:0:99999:7::{self.vypnute.get(m, '')}:" for m in mena), "")}[cmd[1]]

    def _sudo(self, cmd):
        if self.sudo is None:
            return 127, "", "sudo: nie je"
        nic = f"User {cmd[-1]} is not allowed to run sudo on vzor.\n"       # niektoré verzie to píšu na chybový výstup
        return (0, self.sudo[cmd[-1]], "") if cmd[-1] in self.sudo else (1, "", nic)

    def _pvesh(self, cmd):
        return (0, json.dumps(self.ucty), "") if cmd[2] == "/access/users" else super()._pvesh(cmd)

    def _test(self, cmd):
        return (0 if cmd[2] in (self.odkazy if cmd[1] == "-L" else self.subory) else 1), "", ""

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
        if cmd[0] == k13.STRANKA:
            assert k13.DOKLAD_MOZOG in self.subory            # čo stránka hovorí o zálohách, má z dokladu
            return 0, json.dumps([{"id": "stranka", "ok": True, "co": "Stránka Domov je aktuálna.", "rada": ""}]), ""
        if cmd[0] == k13.POMOC:
            return 0, json.dumps([{"id": "pomoc", "co": "Stránka.", "rada": "Oprava.", **self.stranka}]), ""
        return super()._vysledok(cmd)


class PredoslyKrok:
    posledny = False

    def __init__(self, id_, *zistenia):
        self.id, self.zavisi, self.zistenia = id_, (), zistenia

    def over(self, k):
        if isinstance(self.zistenia[0], Exception):
            raise self.zistenia[0]
        return list(self.zistenia)


DOBRE = Zistenie(True, "V poriadku.")


class Domacnost:
    def __init__(self, stav_subor):
        self.h, self.mozog, self.t, self.hlasenia = Pocitac(), Mozog(), ZACIATOK, []
        self.predosle = {i: PredoslyKrok(i, DOBRE) for i in ("01-stroje", "09-moduly", "11-kanal", "12-zalohy")}
        self.k = K.Kontext({"hostitel": self.h, "ha": None, "mozog": self.mozog, "agenti": None},
                           {"zalohy": None, "stav_subor": str(stav_subor)}, None, self.hlasenia.append)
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
    for meno, cesta in (("KOREN", "opt"), ("KLUCE", "bez-klucov"), ("NASTAVENIE_SUBOR", "etc/aktualizacie.json"),
                        ("STAV_SUBOR", "var/aktualizacie.json"), ("ZAMOK", "zamok")):
        monkeypatch.setattr(A, meno, str(tmp_path / cesta))
    return Domacnost(tmp_path / "instalacia.json")


# --- celý krok ------------------------------------------------------------------------------

def test_krok_sa_da_dokoncit_a_druhy_beh_nic_neprepise(dom):
    dom.sprav()
    assert dom.zle() == ["Skúška s človekom nie je hotová, overené sú 0 z 3 vecí."]
    dom.skus("povel", "bez-internetu", "zhasni")
    assert dom.zle() == []
    dom.h.volania.clear(), dom.mozog.volania.clear()
    dom.sprav()
    assert dom.h.zmeny() == [] and dom.mozog.zmeny() == [[k13.STRANKA, "nastav"], [k13.POMOC, "nastav"]]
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


def test_casovac_ktory_spusta_program_priamo_kontrola_odhali(dom):
    dom.sprav()
    cesta = "/etc/systemd/system/redimo-domov-aktualizacia.service"
    nova = dom.h.subory[cesta]
    assert b"ExecStart=/usr/bin/python3 -I -B /opt/redimo-domov/bin/domov aktualizuj --samo\n" in nova
    dom.h.subory[cesta] = nova.replace(b"/usr/bin/python3 -I -B ", b"")
    veta = "Časovač aktualizácií nemá nastavenie z tejto verzie, nemusí sa spustiť."
    assert veta in dom.zle()
    dom.sprav()
    assert veta not in dom.zle() and dom.h.subory[cesta] == nova


def test_bezne_dobre_zistenia_odovzdanie_neopakuje(dom):
    dom.predosle["00-pripravenost"] = PredoslyKrok("00-pripravenost", Zistenie(True, "Procesor stačí.", "Vymeňte ho.", K.CLOVEK))
    dom.sprav()
    assert not [z for z in dom.over() if "Procesor" in z.co]


BEZ_NETU = Zistenie(False, "Internet práve nejde.", "Skontrolujte router.", K.INTERNET)


def test_vypadok_internetu_nie_je_porucha_domu(dom):
    dom.sprav()
    dom.skus("povel", "bez-internetu", "zhasni")
    dom.predosle["00-pripravenost"] = PredoslyKrok("00-pripravenost", DOBRE, BEZ_NETU)
    dom.predosle["01-stroje"] = PredoslyKrok("01-stroje", DOBRE, BEZ_NETU)
    zle = [z for z in dom.over() if not z.ok]
    assert [(z.co, z.caka) for z in zle] == [(k13.BEZ_INTERNETU, K.INTERNET)] and "router" in zle[0].rada
    dom.predosle["09-moduly"] = PredoslyKrok("09-moduly", Zistenie(False, "Svetlá nejdú.", "Opravte ich."))
    assert dom.zle() == ["Nejde ani internet.", "Krok 09-moduly nie je v poriadku: Svetlá nejdú."]
    dom.predosle["00-pripravenost"] = dom.predosle["01-stroje"] = PredoslyKrok("00-pripravenost", DOBRE)
    assert dom.zle() == ["Krok 09-moduly nie je v poriadku: Svetlá nejdú."]


def test_siet_a_neskorsie_kroky_odovzdanie_nezdrzia(dom):
    dom.predosle["15-dalsi"] = PredoslyKrok("15-dalsi", Zistenie(False, "Aplikácia chýba.", "Doplňte ju."))
    dom.predosle["14-siet"] = PredoslyKrok("14-siet", Zistenie(False, "Služba siete nebeží.", "Zapnite ju."))
    dom.sprav()
    dom.skus("povel", "bez-internetu", "zhasni")
    assert dom.zle() == [] and k13.NEDOKONCENE + "Služba siete nebeží. Zapnite ju." in [z.co for z in dom.over()]
    dom.predosle["14-siet"] = PredoslyKrok("14-siet", Zistenie(True, "Sieť čaká na vás.", priznaj=True))
    assert dom.zle() == [] and "Sieť čaká na vás." in [z.co for z in dom.over()]


def test_odovzdanie_je_posledne():
    kroky = K.nacitaj_kroky()
    poradie = K.poradie(kroky)
    assert poradie[-1] == "13-odovzdanie" and poradie.index("12-zalohy") < poradie.index("14-siet")
    assert [i for i, krok in kroky.items() if krok.posledny] == ["13-odovzdanie"]


def test_odlozenu_zalohu_priznaju_doklad_aj_kontrola(dom):
    dom.k.nastavenie["zalohy"] = None
    dom.h.subory[k13.zaloha.STAV_SUBOR] = json.dumps({"odlozena": ZACIATOK}).encode()
    text = dom.sprav()
    assert "Zálohu ste 5. 2. 2027 odložili, domácnosť sa preto nezálohuje." in text and "zalohy pokracovat" in text
    dom.predosle["12-zalohy"] = PredoslyKrok("12-zalohy", Zistenie(True, "Zálohu ste odložili.", priznaj=True))
    dom.skus("povel", "bez-internetu", "zhasni")
    z = dom.over()
    assert K.kod(z) == 0 and Zistenie(True, "Zálohu ste odložili.", priznaj=True) in z


def test_doklad_povie_slovo_na_ktore_jednotka_naozaj_pocuva(dom):
    izby = vzor("miestnosti")
    izby[0]["satelit"] = "assist_satellite.vzor"
    dom.mozog.subory[f"{k13.PROFIL}/miestnosti.json"] = json.dumps(izby).encode()
    assert "je zapísané oslovenie „" in dom.sprav()                             # krok 09 sa jednotiek ešte neopýtal
    dom.mozog.subory[k13.SLOVA] = json.dumps({"slova": {"assist_satellite.a": ["Okay Nabu"],
                                                        "assist_satellite.b": ["Okay Nabu", "Hey Jarvis"]}}).encode()
    assert "v izbe najprv oslovte: „Okay Nabu“ alebo „Hey Jarvis“." in dom.sprav()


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
    assert K.kod(dom.over()) == 1
    dom.mozog.stranka = {"ok": True}
    assert K.kod(dom.over()) == 3                           # ostalo už len to, čo môže urobiť iba človek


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
    veta = "Účet AI Anthropic pri skúške neodpovedal, lebo nemá kredit alebo dosiahol svoj limit."
    dom.mozog.ucty = "Účty AI: Anthropic\n" + json.dumps([{"co": veta, "rada": "Doplňte kredit.", "priznaj": True}])
    text = dom.sprav()
    assert veta in text and "Doplňte kredit." not in text
    dom.mozog.ucty = "Účty AI: Anthropic\n" + json.dumps([{"co": "Účet AI odpovedal.", "rada": "", "priznaj": False}])
    assert "Účet AI" not in dom.sprav()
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
    assert "„Ešte som hore.“" in text and "„Zhasni všetky svetlá.“" in text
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


def test_aktualizacie_v_doklade(dom, monkeypatch):
    assert "sama neaktualizuje" in dom.sprav()
    A._zapis_json(A.NASTAVENIE_SUBOR, {"adresa": "https://example.com/", "funkcne": False})
    A.nastav_aktualizacie("bezpecnostne")
    dom.h.zlyhaj["df"] = "zoznam vydaní tu netreba"
    monkeypatch.setattr(k13, "verzia_stromu", lambda: "0.1.0" + vydanie.VYVOJ)
    assert "sama neaktualizuje" in dom.sprav()
    # Krok ide z novej verzie skôr, než sa zapne. Doklad musí sedieť aj potom, inak by bol hneď po aktualizácii starý.
    monkeypatch.setattr(k13, "verzia_stromu", lambda: "2027.2.0")
    (Path(A.KOREN) / "VERZIA").write_text("0.1.0" + vydanie.VYVOJ + "\n")
    text = dom.sprav()
    monkeypatch.setattr(vydanie, "aktualna", lambda koren: "2027.2.0")
    assert not any("Doklad" in z for z in dom.zle())
    assert "Bezpečnostné opravy sa inštalujú samy. Bežné aktualizácie sú vypnuté." in text
    for prikaz in ("odlozit 7", "odlozit 7 bezpecnostne", "funkcne vypnut", "bezpecnostne vypnut"):
        assert f"`bin/domov aktualizacie {prikaz}`" in text


def test_podpora_v_doklade(dom, monkeypatch):
    nema = "Spojenie s podporou Redima táto verzia ešte nemá."
    text = dom.sprav()                               # kľúče podpory sú skutočné, z vydania
    assert "bin/domov suhlas kanal ano" in text and nema not in text
    moduly = {**vzor("domacnost")["moduly"], "kanal": True}
    dom.mozog.profil(moduly=moduly)
    assert "suhlas kanal ano" in dom.sprav()
    dom.mozog.profil(moduly=moduly, suhlasy={"kanal": True})
    assert "až keď ju schválite" in dom.sprav()
    monkeypatch.setattr(k13, "kluce_redima", dict)   # vydanie bez kľúčov nič nesľúbi, ani keď je kanál zapnutý
    text = dom.sprav()
    assert nema in text and "až keď ju schválite" not in text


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
    dom.mozog.profil(asistent={"meno": "Iris", "vybrala_sama": True})
    assert "Iris je umelá inteligencia. Môže sa mýliť" in dom.sprav()
    karticka = dom.h.subory[k13.KARTICKA_HTML].decode()
    assert "počúva Iris," in karticka and "Kardea" not in karticka and "{{" not in karticka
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
    assert "V tejto miestnosti počúva {{ASISTENTKA}}, hlasová asistentka s umelou inteligenciou." in text
    assert "Ozve sa po oslovení." in text and "size: A6" in text
    assert "V dome sú mikrofóny. Nehovoríte s človekom, ale s umelou inteligenciou" in text
    assert "Mikrofón vypnete prepínačom na jednotke." in text and "Keď má domácnosť účet umelej inteligencie" in text


@pytest.mark.parametrize("ucty, suhlas, udaje", [
    ("žiadny", True, "Čo poviete, spracuje dom sám a nikam to neposiela."),
    ("Anthropic", True, "Jednoduché povely spracuje dom sám. Čomu nerozumie, na to cez internet odpovedá umelá inteligencia, ktorú "
                        "poskytuje Anthropic. Zvuk prepisuje na text dom sám."),
    ("Mistral, Anthropic", False, "Jednoduché povely spracuje dom sám. Čomu nerozumie, na to cez internet odpovedá umelá "
                                  "inteligencia, ktorú poskytuje Mistral alebo Anthropic. Zvuk po oslovení prepisuje na text Mistral."),
    ("Mistral, Google", True, "Jednoduché povely spracuje dom sám. Čomu nerozumie, na to cez internet odpovedá umelá inteligencia, "
                              "ktorú poskytuje Mistral alebo Google. Zvuk po oslovení prepisuje na text Mistral alebo Google. "
                              "Text odpovedí môže nahlas čítať Google.")])
def test_karticka_domu_pomenuje_komu_ide_rec(dom, ucty, suhlas, udaje):
    dom.mozog.ucty = f"Účty AI: {ucty}"
    dom.mozog.profil(suhlasy={"prirodzeny_hlas": suhlas})
    dom.sprav()
    text = dom.h.subory[k13.KARTICKA_HTML].decode()
    Citac(text)
    assert f'<p id="udaje">{udaje}</p>' in text and "Keď má domácnosť účet" not in text and "Mikrofón vypnete" in text


def test_karticku_na_tlac_da_jeden_prikaz_aj_na_stranke_domov(dom):
    prikaz = "scp root@ADRESA:/etc/redimo-domov/karticka.html karticka.html"
    assert f"`{prikaz}`" in dom.sprav() and any(prikaz in h for h in dom.hlasenia)
    assert prikaz.encode() in dom.mozog.subory[k13.DOKLAD_MOZOG]                 # odtiaľ ide do časti Pomoc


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
    assert not z.ok and "2 z 3" in z.co and "Nefungovalo: bez-internetu." in z.rada and not z.caka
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


def kratky(meno):
    return P.odtlacok(verejny(meno))[:P.KRATKY]


@pytest.fixture
def odovzdany(dom, monkeypatch):
    """Dom, ktorému do odovzdania chýba už len to, aby v ňom nikto cudzí nemal prístup."""
    dom.sprav()
    dom.skus("povel", "bez-internetu", "zhasni")
    dom.domov = _spustac()
    monkeypatch.setattr(dom.domov, "vytvor_kontext", lambda: dom.k)
    monkeypatch.setattr(dom.domov.K, "nacitaj_kroky", lambda *a: {dom.krok.id: dom.krok})
    dom.kluce = lambda *riadky: dom.h.subory.update({KLUCE_ROOT[0]: "\n".join(riadky).encode()})
    dom.kod = lambda: dom.domov.main(["over", "13-odovzdanie"])
    return dom


def test_kym_ma_pristup_cudzi_kluc_dom_nie_je_odovzdany(odovzdany, capsys):
    dom = odovzdany
    assert dom.kod() == 0
    von = capsys.readouterr().out
    assert "Cudzí kľúč správcu počítača kontrola nenašla." in von and von.endswith(f"✓ {O.ODOVZDANY}\n")
    vlastny, agent = f"ssh-rsa {verejny('pve')} root@vzor", f"ssh-ed25519 {verejny('agent')} agent-redimo-domov"
    dom.h.sukromne["/root/.ssh/id_rsa"] = f"{vlastny}\n"
    dom.kluce("# poznámka", vlastny, f'from="192.0.2.7" {agent}')
    pred = dom.h.subory[KLUCE_ROOT[0]]
    assert dom.kod() == 3 and dom.h.subory[KLUCE_ROOT[0]] == pred              # kľúče program nikdy nemaže
    (z,) = [x for x in dom.over() if not x.ok]
    assert z.co == f"K počítaču má prístup niekto cudzí: kľúč „agent-redimo-domov“ ({kratky('agent')})."
    von = capsys.readouterr().out
    assert z.caka == K.CLOVEK and f"Treba človeka: {z.rada}" in von and O.ODOVZDANY not in von
    # Agent potom už k počítaču nemá prístup, preto je v rade celý postup aj to, čím si to človek overí.
    for cast in ("vyberte svoj počítač, potom Shell", f"nano {KLUCE_ROOT[0]},", "riadok s koncom „agent-redimo-domov“",
                 "bin/domov over 13-odovzdanie"):
        assert cast in z.rada, cast
    assert z.rada.count(". ") == 1 and "pristup moj" not in z.rada                 # dve vety; agentov kľúč si človek nepotvrdzuje
    # Kľúč, ktorý môže byť jeho, najprv potvrdzuje a jeho riadok mu rada zmazať nepovie. Bez hesla správcu nemá rušiť nič.
    dom.kluce(vlastny, agent, f"ssh-ed25519 {verejny('jana')} jana@notebook")
    rada = dom.krok._over_pristup(dom.k)[0].rada
    assert dom.kod() == 3 and rada.startswith(f"Čo je vaše, nechajte a najprv potvrďte: {P.POTVRD} {kratky('jana')}. ")
    assert "riadok s koncom „agent-redimo-domov“ a riadky, ktoré nepoznáte" in rada and "jana@notebook" not in rada
    assert P.AKO_ROOT in rada and "keď to nejde, nič nerušte" in P.AKO_ROOT
    dom.kluce(vlastny)
    assert dom.kod() == 0
    assert "nano /root/.ssh/authorized_keys" in "\n".join(dom.hlasenia) and "nano /root/.ssh/authorized_keys" in dom.doklad()
    assert licencie.povod().text().rstrip("\n") in dom.hlasenia                  # záver inštalácie: pôvod z jadro/povod.json


@pytest.mark.parametrize("riadok, meno", [
    ('command="echo ssh-rsa {pve} root@vzor" ssh-ed25519 {agent} x', "x"),        # kľúč počítača je len v príkaze
    ('command="a \\" ssh-rsa {pve} b" ssh-ed25519 {agent} x', "x"),
    ("ssh-ed25519 {agent}", "…" + verejny("agent")[-12:]), ("nezrozumiteľný riadok", "…teľný riadok"),
    ("ssh-ed25519 AAAAzle! x", "…9 AAAAzle! x"), ("sk-ssh-ed25519@" + "openssh.com {agent} x\r", "x")])
def test_cudzi_kluc_sa_neda_ukryt(dom, riadok, meno):
    dom.h.sukromne["/root/.ssh/id_rsa"] = f"ssh-rsa {verejny('pve')} root@vzor"
    dom.h.subory[KLUCE_ROOT[1]] = riadok.format(pve=verejny("pve"), agent=verejny("agent")).encode()
    (p,) = P.kluce(dom.h)
    assert (p.stav, p.meno, p.id) == ("cudzi", meno, P.odtlacok(verejny("agent")) if "{agent}" in riadok else "")
    z = P.zistenia(dom.h)[0]
    assert z.caka == K.CLOVEK and f"nano {KLUCE_ROOT[1]}," in z.rada


def test_kluc_pocitaca_je_len_ten_ku_ktoremu_ma_sukromnu_cast(odovzdany):
    dom, agent = odovzdany, f"ssh-ed25519 {verejny('agent')} agent"
    dom.kluce(agent)
    dom.h.subory.update({f"/root/.ssh/{m}.pub": agent.encode() for m in P.KLUCE_POCITACA})      # .pub si napíše ktokoľvek
    assert dom.kod() == 3
    dom.h.sukromne["/root/.ssh/id_ed25519"] = agent
    assert dom.kod() == 0 and [p.stav for p in P.kluce(dom.h)] == ["pocitac"]


def test_potvrdenie_plati_na_kluc_nie_na_popis_a_zanikne_s_nim(odovzdany):
    dom, moj = odovzdany, f"ssh-ed25519 {verejny('jana')} jana@notebook"
    dom.kluce(moj, f"ssh-ed25519 {verejny('agent')} agent")
    assert P.potvrd(dom.h, kratky("jana"), lambda otazka: False)[0] == 3 and P.potvrdene(dom.h) == {}
    assert P.potvrd(dom.h, kratky("jana") + ".", lambda otazka: "jana@notebook" in otazka)[0] == 0
    assert list(P.potvrdene(dom.h)) == [P.odtlacok(verejny("jana"))] and dom.kod() == 3
    dom.kluce(moj, f"ssh-ed25519 {verejny('agent')} jana@notebook")                 # agentov kľúč s popisom majiteľa
    assert [p.stav for p in P.kluce(dom.h)] == ["moj", "cudzi"] and dom.kod() == 3
    dom.kluce(moj.replace("jana@notebook", "iný popis"))
    assert dom.kod() == 0
    assert Zistenie(True, f"K počítaču máte vlastný prístup, ktorý ste potvrdili: kľúč „iný popis“ ({kratky('jana')}).",
                    priznaj=True) in dom.over()
    dom.kluce()
    assert dom.kod() == 0 and P.potvrdene(dom.h) == {}
    dom.kluce(moj)                                                                  # vrátil sa, potvrdzuje sa znova
    assert dom.kod() == 3
    dom.h.subory[P.POTVRDENE] = b"{pokazene"
    assert dom.kod() == 3


def test_kluc_ktory_podpisuje_dalsie_sa_potvrdit_neda(odovzdany):
    dom, jana = odovzdany, f"ssh-ed25519 {verejny('jana')} jana"
    dom.h.sukromne["/root/.ssh/id_rsa"] = f"ssh-rsa {verejny('pve')} root@vzor"
    for riadok in (f'no-pty,Cert-Authority,principals="a,b c" {jana}', f"cert-authority ssh-rsa {verejny('pve')} root@vzor"):
        dom.kluce(riadok)
        assert dom.kod() == 3
        z = dom.krok._over_pristup(dom.k)[0]
        assert ", podpisuje ďalšie kľúče)" in z.co and "sa potvrdiť nedá" in z.rada and "pristup moj" not in z.rada
        kod, veta = P.potvrd(dom.h, P.kluce(dom.h)[0].id, lambda otazka: pytest.fail("nie je na čo sa pýtať"))
        assert kod == 2 and "Potvrdiť sa to nedá" in veta and P.potvrdene(dom.h) == {}
    dom.kluce(f"cert-authority {jana}", jana)                       # potvrdený obyčajný riadok podpisujúcemu nepomôže
    assert P.potvrd(dom.h, kratky("jana"), lambda otazka: "podpisuje" not in otazka)[0] == 0
    assert [p.stav for p in P.kluce(dom.h)] == ["cudzi", "moj"] and dom.kod() == 3
    dom.kluce(f'command="echo ,cert-authority," {jana}')                         # v príkaze to nič neznamená
    assert dom.kod() == 0


def test_necitatelny_subor_s_klucmi_je_chyba_nie_cakanie(odovzdany, monkeypatch):
    dom, povodne = odovzdany, odovzdany.h.citaj
    dom.h.odkazy.add(KLUCE_ROOT[0])                     # v Proxmoxe odkaz do /etc/pve, ktoré práve nie je pripojené
    assert dom.kod() == 1 and "práve chýba" in dom.krok._over_pristup(dom.k)[0].co
    dom.h.odkazy.clear()
    assert dom.kod() == 0

    def citaj(cesta):
        if cesta == KLUCE_ROOT[1]:
            raise PermissionError(13, "zakázané")
        return povodne(cesta)
    monkeypatch.setattr(dom.h, "citaj", citaj)
    assert dom.kod() == 1
    (z,) = [x for x in dom.over() if not x.ok]
    assert z.co == f"Nedá sa overiť, kto sa môže do počítača prihlásiť: {KLUCE_ROOT[1]} sa nedá prečítať (zakázané)."


def test_vlastny_kluc_potvrdi_len_clovek_vo_svojom_terminali(odovzdany, monkeypatch, capsys):
    dom = odovzdany
    dom.h.sukromne["/root/.ssh/id_ed25519"] = f"ssh-ed25519 {verejny('pve')} root@vzor"
    dom.kluce(f"ssh-ed25519 {verejny('pve')} root@vzor", f"ssh-ed25519 {verejny('jana')} jana@notebook")

    def domov(*volby, odpoved=None):
        monkeypatch.setattr("sys.stdin", io.StringIO(f"{odpoved}\n"))
        for prud in ("stdin", "stdout"):
            monkeypatch.setattr(f"sys.{prud}.isatty", lambda: odpoved is not None)
        kod = dom.domov.main(["pristup", *volby])
        return kod, *capsys.readouterr()
    moj = "moj", kratky("jana")
    kod, von, chyba = domov(*moj)
    assert (kod, von, P.POTVRDENE in dom.h.subory) == (3, "", False)
    assert f"len človek. Nech vo svojom termináli spustí: bin/domov pristup moj {kratky('jana')}\n" in chyba
    monkeypatch.setattr("sys.stdin", io.StringIO("áno\n"))
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)   # výstup ide agentovi do súboru, vstup je terminál
    assert dom.domov.main(["pristup", *moj]) == 3 and "Napíšte áno" not in capsys.readouterr().err

    kod, von, _ = domov()
    assert kod == 3 and f"- kľúč „root@vzor“ ({kratky('pve')}), patrí tomuto počítaču\n" in von
    assert f"- kľúč „jana@notebook“ ({kratky('jana')}), cudzí\n" in von and "heslo správcu" in von
    assert domov(*moj, odpoved="nie")[0] == 3 and P.potvrdene(dom.h) == {}
    kod, von, chyba = domov(*moj, odpoved="ano")
    assert kod == 0 and "je váš." in von and "„jana@notebook“" in chyba
    kod, von, _ = domov("--json")
    data = json.loads(von)
    assert (kod, data["pristup"], [(p["meno"], p["stav"]) for p in data["zoznam"]]) == (
        0, 0, [("root@vzor", "pocitac"), ("jana@notebook", "moj")])
    assert domov("moj", kratky("pve"), odpoved="áno")[0] == 0 and len(P.potvrdene(dom.h)) == 1      # nie je čo potvrdzovať
    for zle in (("moj",), ("moj", "SHA256:"), ("moj", kratky("agent")), ("moj", kratky("jana")[:-1]), ("moj", "root@pam")):
        assert domov(*zle, odpoved="áno")[0] == 2, zle


def test_kluce_sa_hladaju_tam_kde_ich_cita_server_ssh(dom):
    miesta = ("/etc/ssh/kluce/root", "/root/.ssh/iny", *KLUCE_ROOT)
    dom.h.subory.update({c: f"ssh-ed25519 {verejny(c)} {i}".encode() for i, c in enumerate(miesta)})
    assert [p.meno for p in P.kluce(dom.h)] == ["2", "3"]
    dom.h.nastavenie_ssh = 0, "authorizedkeysfile /etc/ssh/kluce/%u none %h/.ssh/iny\n", ""
    assert [(p.meno, p.subor) for p in P.kluce(dom.h)] == [("0", miesta[0]), ("1", miesta[1])]
    assert f"nano {miesta[0]} a potom nano {miesta[1]}, zmažte riadky, ktoré nepoznáte" in P.zistenia(dom.h)[0].rada
    dom.h.nastavenie_ssh = 127, "", "sshd: nie je"                       # bez servera SSH platia predvolené miesta
    assert [p.meno for p in P.kluce(dom.h)] == ["2", "3"]
    dom.h.nastavenie_ssh = 255, "", "riadok 1\nzlé nastavenie\n"
    z = P.zistenia(dom.h)
    assert K.kod(z) == 1 and "nastavenie servera SSH sa nedá prečítať (zlé nastavenie)" in z[0].co


@pytest.mark.parametrize("riadok, skupiny, sudo", [
    ("toor:x:0:0::/home/toor:/usr/sbin/nologin", "", None),                  # uid 0 je správca vždy
    ("pomoc:x:1001:1001::/home/pomoc:/bin/bash", "", "(ALL) NOPASSWD: ALL"),   # pravidlo v /etc/sudoers.d
    ("pomoc:x:1001:1001::/home/pomoc:/bin/bash", "sudo:x:27:iny,pomoc", None),
    ("pomoc:x:1001:998::/home/pomoc:", "wheel:x:998:", None)], ids=["uid 0", "sudoers", "sudo", "wheel"])
def test_ucet_s_pravami_spravcu_je_cudzi_kym_ho_majitel_nepotvrdi(odovzdany, riadok, skupiny, sudo):
    dom, h, meno = odovzdany, odovzdany.h, riadok.split(":")[0]
    h.passwd.append(riadok)
    h.skupiny, h.sudo = skupiny, sudo and {meno: f"User {meno} may run the following commands on vzor:\n    {sudo}\n"}
    assert dom.kod() == 3
    (z,) = [x for x in dom.over() if not x.ok]
    assert z.co == f"K počítaču má prístup niekto cudzí: účet „{meno}“." and z.caka == K.CLOVEK
    # Vlastný účet sa najprv potvrdí a cudzí sa len vypne: jediný prístup majiteľa rada nikdy nezmaže.
    assert z.rada.index(f"{P.POTVRD} {meno}. ") < z.rada.index(P.AKO_ROOT) < z.rada.index(f"usermod --lock --expiredate 1 {meno}")
    assert "userdel" not in z.rada and "zmaž" not in z.rada
    h.vypnute[meno] = "1"                                                    # čo urobí príkaz z rady
    assert dom.kod() == 0
    h.vypnute[meno] = str(int(time.time()) // DEN + 30)                      # skončí až o mesiac
    assert dom.kod() == 3
    assert P.potvrd(h, meno, lambda otazka: f"účet „{meno}“" in otazka)[0] == 0 and dom.kod() == 0
    # Do potvrdeného účtu si agent mohol pridať vlastný kľúč.
    h.subory[f"/home/{meno}/.ssh/authorized_keys"] = f"ssh-ed25519 {verejny('agent')} agent-redimo-domov".encode()
    assert dom.kod() == 3
    (z,) = [x for x in dom.over() if not x.ok]
    assert f"kľúč „agent-redimo-domov“ ({kratky('agent')}) v účte {meno}." in z.co
    assert f"nano /home/{meno}/.ssh/authorized_keys, zmažte" in z.rada


def test_ucet_bez_prav_spravcu_pristupom_nie_je_a_co_sa_neda_zistit_je_chyba(odovzdany):
    dom, h = odovzdany, odovzdany.h
    h.passwd += ["petra:x:1003:1003::/home/petra:/bin/bash", "sluzba:x:997:27::/var/lib/sluzba:/usr/sbin/nologin"]
    h.skupiny, h.sudo = "nezmysel\nsudo:x:27:sluzba", {"sluzba": "User sluzba may run the following commands on vzor:\n    ALL\n"}
    h.subory["/home/petra/.ssh/authorized_keys"] = f"ssh-ed25519 {verejny('petra')} petra".encode()
    assert dom.kod() == 0 and ["getent", "group", "sudo", "wheel"] in h.volania          # adm správca nie je
    h.sudo["petra"] = "sudo: 1 incorrect password attempt\n"
    assert dom.kod() == 1
    (z,) = [x for x in dom.over() if not x.ok]                             # rovnaký dôvod sa nehovorí dvakrát
    assert "práva účtu petra sa nedajú zistiť, spustite sudo -l -U petra." in z.co
    h.passwd.clear()
    assert dom.kod() == 1


def test_hranicu_kontroly_priznava_doklad_aj_navod(dom):
    navod = " ".join((REPO / "docs/NAVOD-CLOVEK.md").read_text(encoding="utf-8").split())
    assert O.HRANICA in dom.sprav() and O.HRANICA in navod
    for cast in ("zabudnutý prístup, nie úmyselne skrytý", "s agentom, ktorému verí", "po odovzdaní zmení heslo správcu"):
        assert cast in O.HRANICA
    assert O.ODOVZDANY.endswith("cudzí prístup k počítaču nenašla.")             # čo nenašla, nie čo v počítači nie je


SSHD, VLOZENE = "/etc/ssh/sshd_config", "/etc/ssh/sshd_config.d/50-iny.conf"


@pytest.mark.parametrize("riadok", ["authorizedkeyscommand /usr/local/bin/kluce %u", "trustedusercakeys /etc/ssh/ca.pub",
                                    "authorizedprincipalscommand /usr/local/bin/mena %u", "hostbasedauthentication yes"])
def test_ina_cesta_cez_ssh_je_neprecitany_stav(odovzdany, riadok):
    dom, bezne = odovzdany, odovzdany.h.nastavenie_ssh[1] + "".join(f"{v} {h}\n" for v, h in P.INE_CESTY_SSH.items())
    dom.h.nastavenie_ssh = 0, bezne, ""
    assert dom.kod() == 0
    dom.h.nastavenie_ssh = 0, bezne.replace(f"{riadok.split()[0]} {P.INE_CESTY_SSH[riadok.split()[0]]}", riadok), ""
    assert dom.kod() == 1
    (z,) = [x for x in dom.over() if not x.ok]
    assert f"„{riadok}“" in z.co and SSHD in z.co and not z.caka


@pytest.mark.parametrize("subory, riadok, kde", [
    ({SSHD: "Match Address 192.0.2.7\n"}, "Match Address 192.0.2.7", SSHD),
    ({SSHD: "include sshd_config.d/*.conf\n", VLOZENE: "\tmatch user=root localport=2222\n"},
     "match user=root localport=2222", VLOZENE),
    ({SSHD: "Include /etc/iny\n", "/etc/iny": f"Include {VLOZENE}\nInclude /etc/iny\n", VLOZENE: "Match Host vzor"},
     "Match Host vzor", VLOZENE)], ids=["adresa", "vložený súbor", "vložený vo vloženom"])
def test_nastavenie_ssh_len_pre_niektore_spojenia_je_neprecitany_stav(odovzdany, subory, riadok, kde):
    dom = odovzdany
    dom.h.subory[SSHD] = (b"Include /etc/ssh/sshd_config.d/*.conf\nMatch User jana,petra\nMatch Group sudo\nMatch all\n"
                          b"#Match Address x")
    assert dom.kod() == 0                                     # podľa účtu sa nastavenia pýtame
    dom.h.subory.update({c: t.encode() for c, t in subory.items()})
    assert dom.kod() == 1
    (z,) = [x for x in dom.over() if not x.ok]
    assert f"v {kde} je riadok „{riadok}“" in z.co and not z.caka


def test_domov_spravcu_je_ten_zo_systemu(dom):
    dom.h.passwd[0] = "root:x:0:0:root:/srv/spravca:/bin/bash"
    dom.h.subory["/srv/spravca/.ssh/authorized_keys"] = f"ssh-ed25519 {verejny('agent')} agent".encode()
    assert [(p.meno, p.subor) for p in P.kluce(dom.h)] == [("agent", "/srv/spravca/.ssh/authorized_keys")]


def test_cudzi_ucet_a_token_v_proxmoxe_su_tiez_pristup(odovzdany):
    dom = odovzdany
    dom.h.ucty += [{"userid": "stary@pve", "enable": 0, "tokens": [{"tokenid": "x"}]}]                # vypnutý sa neprihlási
    assert dom.kod() == 0
    dom.h.ucty[0]["tokens"] = [{"tokenid": "agent", "privsep": 0}]
    dom.h.ucty += [{"userid": "agent@pve", "enable": 1}]
    assert dom.kod() == 3
    (z,) = [x for x in dom.over() if not x.ok]
    assert z.co == "K počítaču má prístup niekto cudzí: účet „agent@pve“ a token „root@pam!agent“." and "API Tokens" in z.rada
    # Výkričník v mene tokenu by terminál bez úvodzoviek rozvinul.
    assert z.rada.startswith(f"Čo je vaše, nechajte a najprv potvrďte: {P.POTVRD} agent@pve alebo 'root@pam!agent'. ")
    assert P.AKO_ROOT in z.rada
    assert P.potvrd(dom.h, "agent@pve", lambda otazka: True)[0] == 0
    assert f"{P.POTVRD} 'root@pam!agent'. " in P.zistenia(dom.h)[-1].rada
    assert P.potvrd(dom.h, "root@pam!agent", lambda otazka: True)[0] == 0 and dom.kod() == 0
    del dom.h.ucty[0]["tokens"]
    assert dom.kod() == 0 and list(P.potvrdene(dom.h)) == ["agent@pve"]
    dom.h.zlyhaj["pvesh get /access/users"] = "nejde"
    assert dom.kod() == 1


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
    env = dict(os.environ, REDIMO_DOMOV_STROJE="testy.test_krok_odovzdanie",
               PYTHONPATH=os.pathsep.join(filter(None, (str(REPO / "testy"), os.environ.get("PYTHONPATH")))))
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
    A.nastav_aktualizacie("vsetky")
    dom.h.zlyhaj["df"] = "sieť nejde"
    dom.sprav()
    assert any("nepodarilo zapnúť" in m and "beží ďalej" in m for m in dom.hlasenia)
    assert any(z.ok and "podpísané vydanie ešte nie je zapnuté" in z.co for z in dom.over())
