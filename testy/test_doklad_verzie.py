"""Aktualizácia a návrat pri neukončenom odovzdaní. Stroje aj ich stav sú iba v pamäti."""
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from rd import aktualizacia as A
from rd import kroky as K
from rd.stroj import Vystup


DOKLAD = "13-odovzdanie"
STARA, NOVA = "2027.1.1", "2027.1.2"


class DokladVerzie(TestCase):
    def setUp(self):
        self.h = Mock(meno="hostitel")
        self.h.spusti.return_value = Vystup(0, "", "")
        self.k = K.Kontext({"hostitel": self.h}, {}, None, lambda veta: None)
        self.a = A.Aktualizacia(self.k, cakaj=lambda s: None)
        self.historia = self.enterContext(patch.object(K, "zaznam", return_value={"ok": False}))
        self.a._domov = Mock()
        self.a._zle_kroky = Mock(return_value=[])
        self.a._otazka = Mock(return_value="")
        self.a._povedz_podpore = Mock()
        self.a._ohlas_doplnky = Mock()
        self.a._uprac = Mock()
        self.a._zapni = Mock()
        self.r = dict(verzia=NOVA, z_verzie=STARA, cas=1, snimka="s", jednotky={}, kroky=["09-moduly"],
                      faza="vratene", rucne=True, zmeny=["Nová verzia."])
        self.enterContext(patch.object(A, "nacitaj_stav", return_value={"rozrobene": self.r}))
        self.enterContext(patch.object(A, "zapis_stav"))
        self.enterContext(patch.object(A, "upozorni"))

    def plan(self, hotove, pokazene=()):
        def krok(id_):
            return SimpleNamespace(id=id_, nazov=id_, clovek="", zavisi=("09-moduly",) if id_ == DOKLAD else (),
                                   posledny=id_ == DOKLAD, sprav=lambda k: None)
        kroky = {i: krok(i) for i in ("09-moduly", DOKLAD, "15-aplikacia")}
        with patch.object(K, "nacitaj_kroky", return_value=kroky):
            return K.plan(self.k, hotove=hotove, pokazene=pokazene, zname=list(kroky))

    def test_plan_novej_verzie_aj_pre_stary_aktualizator(self):
        hotove = ["09-moduly", "15-aplikacia"]
        plan = self.plan(hotove)
        self.assertEqual([k["id"] for k in plan], [*hotove, DOKLAD])
        self.assertFalse(plan[-1]["musi"] or plan[-1]["novy"])
        self.assertEqual(self.plan(hotove, [DOKLAD]), plan)
        self.assertTrue(self.plan([*hotove, DOKLAD])[-1]["musi"])

    def test_doklad_bez_historie_a_rozostavany_dom(self):
        self.historia.return_value = {}
        self.assertEqual(self.plan(["09-moduly"])[-1]["id"], DOKLAD)
        self.h.spusti.return_value = Vystup(1, "", "")
        self.assertEqual([k["id"] for k in self.plan(["09-moduly"])], ["09-moduly"])
        self.a._navrat()
        self.a._domov.assert_not_called()

    def test_navrat_len_programov_posle_krok_aj_starej_verzii(self):
        self.a._pokazene = Mock(return_value=[])
        self.a._domov.return_value = Vystup(0, json.dumps({"kroky": self.plan(["09-moduly"])}), "")
        self.a._plan(STARA, ["09-moduly"], {"09-moduly": "hotovy", DOKLAD: "nehotovy"})
        volby = self.a._domov.call_args.args
        self.assertEqual(volby[:2], (STARA, "plan"))
        self.assertEqual(volby[volby.index("--pokazene") + 1], DOKLAD)

    def test_aktualizacia_nezahladi_cakanie_ani_chybu(self):
        for kod in (3, 1):
            with self.subTest(kod=kod):
                self.a._domov.return_value = Vystup(kod, "", "")
                ostalo = self.a._sprav_kroky(NOVA, [self.plan(["09-moduly"])[-1]])
                vysledok = self.a._dokonci(dict(self.r, ostalo=ostalo))
                self.assertEqual(vysledok.kod, kod)
                self.assertNotIn("Nemusíte robiť nič", vysledok.text)
                self.assertIn("čaká na vás" if kod == 3 else "neprešla", vysledok.text)
                self.a._domov.assert_called_once_with(NOVA, "sprav", DOKLAD)
                self.a._domov.reset_mock()

    def test_navrat_snimky_obnovi_doklad_raz_zo_stareho_stromu(self):
        for kod in (0, 3, 1):
            with self.subTest(kod=kod):
                self.a._domov.return_value = Vystup(kod, "", "")
                vysledok = self.a._navrat()
                self.a._domov.assert_called_once_with(STARA, "sprav", DOKLAD)
                self.a._domov.reset_mock()
                self.assertEqual(vysledok.kod, kod)
                self.assertEqual(vysledok.udaje["kroky_na_pozretie"], [DOKLAD] if kod == 1 else [])

    def test_povinny_doklad_sa_po_navrate_nerobi_dvakrat(self):
        self.r["kroky"].append(DOKLAD)
        self.a._navrat()
        self.a._zle_kroky.assert_called_once_with(STARA, self.r["kroky"])
        self.a._domov.assert_not_called()
