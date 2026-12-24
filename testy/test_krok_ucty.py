"""Krok 05-ucty cez falošný stroj mozog."""
import json

import pytest

from rd import kroky as K
from rd.kroky import k05_ucty as k05
from rd.stroj import ChybaPrikazu, Stroj, Vystup


class Mozog(Stroj):
    def __init__(self, ucty="žiadny"):
        self.meno, self.ucty, self.subory, self.volania = "mozog", ucty, {}, []
        self.zapisane, self.bezi, self.zapnuta, self.adresa = None, False, False, "0.0.0.0"
        self.chranena, self.nft_chyba, self.novy_kluc = False, False, False

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.volania.append(list(prikaz))
        kod, text = 0, ""
        if prikaz == [k05.BRANA, "over"]:
            kod, text = (0 if self.zapisane == self.ucty else 1), f"Účty AI: {self.ucty}\n"
        elif prikaz == [k05.BRANA, "zapis"]:
            text = "nezmenené\n" if self.zapisane == self.ucty else "zmenené\n"
            self.zapisane = self.ucty
        elif prikaz[0] == k05.SIET:
            self.chranena = self.chranena or (prikaz[1] == "nastav" and not self.nft_chyba)
            kod = 0 if self.chranena else 1
            text = json.dumps([{"id": "ochrana", "ok": self.chranena, "co": "Stav ochrany.", "rada": "Vzorová rada."}])
        elif prikaz[:2] == ["systemctl", "is-active"]:
            kod, text = (0, "active\n") if self.bezi else (3, "inactive\n")
        elif prikaz[:2] == ["systemctl", "is-enabled"]:
            kod, text = (0, "enabled\n") if self.zapnuta else (1, "disabled\n")
        elif prikaz[:2] == ["systemctl", "enable"]:
            self.zapnuta = True
        elif prikaz[:2] == ["systemctl", "restart"]:
            self.bezi, self.novy_kluc = True, False
        elif prikaz[:2] == ["systemctl", "show"]:
            text = "@1766500000\n"
        elif prikaz[0] == "find":
            assert prikaz[-2:] == ["-newermt", "@1766500000"]
            text = "/run/kardea/trezor/mistral.env\n" if self.novy_kluc else ""
        elif prikaz[0] == "curl":
            text = "200" if self.bezi else "000"
        elif prikaz[0] == "ss":
            text = f"LISTEN 0 2048 {self.adresa}:4000 0.0.0.0:*\n" if self.bezi else ""
        return Vystup(kod, text, "")

    def citaj(self, cesta):
        if cesta not in self.subory:
            raise ChybaPrikazu(cesta)
        return self.subory[cesta]

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        self.subory[cesta] = obsah


@pytest.fixture
def k():
    return K.Kontext({"mozog": Mozog()}, {}, None, lambda m: None)


def test_bez_uctu_krok_prejde_a_povie_co_chyba(k):
    assert not all(z.ok for z in K.over_krok(k05.KROK, k))
    k05.KROK.sprav(k)
    z = K.over_krok(k05.KROK, k)
    assert all(x.ok for x in z), [x.co for x in z if not x.ok]
    assert any("Rozhovor je vypnutý" in x.co and "domov-trezor vloz" in x.co for x in z)
    # Účet zanikol, ale pamäť na neho ešte čaká: aj vtedy krok povie, že rozhovor nejde.
    s = k.stroje["mozog"]
    s.ucty = s.zapisane = "žiadny. Pamäť čaká na účet Vzor, s iným by sa musela celá prepočítať"
    assert any("Rozhovor je vypnutý" in x.co for x in K.over_krok(k05.KROK, k))


def test_novy_ucet_sa_prejavi_a_druhy_beh_nerestartuje(k):
    s = k.stroje["mozog"]
    k05.KROK.sprav(k)
    s.ucty = "Mistral"
    z = K.over_krok(k05.KROK, k)
    assert [x.ok for x in z].count(False) == 1 and "nezodpovedá účtom" in z[0].co
    k05.KROK.sprav(k)
    assert all(x.ok for x in K.over_krok(k05.KROK, k))
    s.volania.clear()
    k05.KROK.sprav(k)
    assert not any("restart" in v or "daemon-reload" in v for v in s.volania)
    s.novy_kluc = True                                         # vymenený kľúč toho istého účtu, nastavenie sa nemení
    assert [x.co for x in K.over_krok(k05.KROK, k) if not x.ok] == ["Kľúče v trezore sú novšie než bežiaca brána modelov."]
    k05.KROK.sprav(k)
    assert ["systemctl", "restart", k05.JEDNOTKA] in s.volania and all(x.ok for x in K.over_krok(k05.KROK, k))


def test_brana_dostupna_zo_siete_bez_ochrany_je_chyba(k):
    s = k.stroje["mozog"]
    k05.KROK.sprav(k)
    assert any("najviac Home Assistant" in x.co for x in K.over_krok(k05.KROK, k))
    s.chranena = False
    zle = [x.co for x in K.over_krok(k05.KROK, k) if not x.ok]
    assert len(zle) == 1 and "0.0.0.0" in zle[0]
    s.adresa = "127.0.0.1"                                    # staršia inštalácia, zo siete nedostupná
    assert all(x.ok for x in K.over_krok(k05.KROK, k))
    s.bezi = False
    assert any("na žiadnej adrese" in x.co and not x.ok for x in K.over_krok(k05.KROK, k))


def test_ochrana_portu_je_skor_ako_sluzba_v_sieti(k):
    s = k.stroje["mozog"]
    s.nft_chyba = True
    with pytest.raises(ChybaPrikazu, match="Stav ochrany. Vzorová rada."):
        k05.KROK.sprav(k)
    assert not any(c.startswith("/etc/systemd") for c in s.subory) and not any(v[0] == "systemctl" for v in s.volania)
    s.nft_chyba = False
    k05.KROK.sprav(k)
    assert set(s.subory) == {f"/opt/kardea/bin/{m}" for m in k05.PROGRAMY} | {f"/etc/systemd/system/{m}" for m in k05.JEDNOTKY} | {
        f"/opt/kardea/litellm/{m}" for m in k05.PRAVDA}
    assert s.volania.index([k05.SIET, "nastav"]) < s.volania.index(["systemctl", "restart", k05.JEDNOTKA])


def test_zmena_kontroly_pravdy_restartuje_branu(k):
    s = k.stroje["mozog"]
    k05.KROK.sprav(k)
    s.subory[f"/opt/kardea/litellm/{k05.PRAVDA[1]}"] = b"{}"                # staršie vydanie
    s.volania.clear()
    k05.KROK.sprav(k)
    assert ["systemctl", "restart", k05.JEDNOTKA] in s.volania and ["systemctl", "daemon-reload"] not in s.volania


def test_skuska_nasucho_nic_nezmeni(k):
    skuska = K.nasucho(k)
    k05.KROK.sprav(skuska)
    assert k.stroje["mozog"].subory == {} and {"prikaz": [k05.SIET, "nastav"]} in skuska.stroje["mozog"].zaznam
