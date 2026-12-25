"""Krok 04-ha cez falošný stroj mozog."""
import json

import pytest

from rd import kroky as K
from rd.kroky import k04_ha as k04
from rd.stroj import ChybaPrikazu, Stroj, Vystup

DOBRE = [{"id": "nastavenie", "ok": True, "co": "Nastavené.", "rada": ""}]
ZLE = [{"id": "core_ssh", "ok": False, "co": "Doplnok nebeží.", "rada": "Pozrite záznam doplnku."}]


class Mozog(Stroj):
    def __init__(self, *aktivne):
        self.meno, self.aktivne, self.subory, self.volania = "mozog", set(aktivne), {}, []
        self.vystup = DOBRE

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.volania.append(list(prikaz))
        if prikaz == [k04.SPUSTAC, "zoznam"]:
            return Vystup(0, "".join(f"{m} aktívny\n" for m in sorted(self.aktivne)), "")
        if prikaz[0] == "sh":
            self.aktivne.add(k04.KLUC)
        if prikaz[0] == k04.PROGRAM:
            return Vystup(0, json.dumps(self.vystup, ensure_ascii=False), "")
        return Vystup(0, "", "")

    def citaj(self, cesta):
        if cesta not in self.subory:
            raise ChybaPrikazu(cesta)
        return self.subory[cesta]

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        self.subory[cesta] = obsah


class Ha:
    meno = "ha"

    def __init__(self, adresa="192.0.2.10"):
        self._adresa = adresa

    def adresa(self):
        return self._adresa


def kontext(mozog, ha=None):
    return K.Kontext({"mozog": mozog, "ha": ha or Ha()}, {}, None, lambda m: None)


def test_bez_tokenu_krok_nic_nezmeni_a_povie_co_ma_urobit_clovek():
    s = Mozog()
    k04.KROK.sprav(kontext(s))
    z = K.over_krok(k04.KROK, kontext(s))
    assert K.kod(z) == 3 and "domov-trezor vloz HA_TOKEN" in z[0].rada
    assert s.subory == {} and s.volania == [[k04.SPUSTAC, "zoznam"]] * 2


def test_neplatny_token_caka_na_cloveka_ina_chyba_nie():
    s = Mozog("HA_TOKEN")
    s.vystup = [{**ZLE[0], "caka": "clovek"}]
    k04.KROK.sprav(kontext(s))                          # nie je to chyba kroku, povie to jeho kontrola
    assert K.kod(K.over_krok(k04.KROK, kontext(s))) == 3
    s.vystup += ZLE
    with pytest.raises(ChybaPrikazu, match="Doplnok nebeží."):
        k04.KROK.sprav(kontext(s))
    assert K.kod(K.over_krok(k04.KROK, kontext(s))) == 1


def test_kluc_vznikne_raz_a_jeho_hodnota_neopusti_stroj():
    s = Mozog("HA_TOKEN")
    k04.KROK.sprav(kontext(s))
    k04.KROK.sprav(kontext(s))
    nove = [v for v in s.volania if v[0] == "sh"]
    assert len(nove) == 1 and "ssh-keygen" in nove[0][2] and "rm -rf" in nove[0][2]
    assert not any("ha-ssh" in str(v) for v in s.volania if v[0] != "sh")        # nečíta sa ani inak
    assert [k04.PROGRAM, "priprav", "--ha", "192.0.2.10", "--pasmo", "Europe/Bratislava"] in s.volania


def test_neuspech_programu_je_chyba_s_radou():
    s = Mozog("HA_TOKEN")
    s.vystup = ZLE
    with pytest.raises(ChybaPrikazu, match="Doplnok nebeží. Pozrite záznam doplnku."):
        k04.KROK.sprav(kontext(s))
    z = K.over_krok(k04.KROK, kontext(s))
    assert [x.ok for x in z] == [False]


def test_kontrola_len_cita_a_nezrozumitelny_vystup_nie_je_uspech():
    s = Mozog("HA_TOKEN")
    assert all(z.ok for z in K.over_krok(k04.KROK, kontext(s)))
    assert s.volania == [[k04.SPUSTAC, "zoznam"], [k04.PROGRAM, "over", "--ha", "192.0.2.10"]]
    for text in ("", "{}", "null", '[{"ok": 1}]'):
        assert [z.ok for z in k04.rozbor_zisteni(text)] == [False], text
    assert not K.over_krok(k04.KROK, kontext(s, Ha(None)))[0].ok
