"""Modul pamat: zapamätať, nájsť, zabudnúť a pripomenúť vo virtuálnom čase. Pamäť je skutočný program nad SQLite, zoznam úloh
a rozhovor sú napodobené podľa odpovedí Home Assistanta."""
import itertools
import json
import shutil
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from testy import pomoc_moduly as p
from testy.pomoc_moduly import km
from testy.test_pamat import Sqlite, kp

PASMO = ZoneInfo("Europe/Bratislava")
ZOZNAM, PAMAT = "todo.redimo_domov_pamat_pripomienky", "sensor.redimo_domov_pamat"
JANA, PETER = "device_tracker.vzor_telefon_jana", "device_tracker.vzor_telefon_peter"
STREDA = datetime(2026, 1, 14, 10, 0, tzinfo=PASMO)


def profil(oslovovanie="vykanie"):
    """Vzorová domácnosť, v ktorej má telefón každý; inak by dom nikdy nebol prázdny."""
    d = p.vzor()
    osoby = tuple(o for o in d.osoby if o.pritomnost)
    return p.uprav(d, osoby=osoby, roly={**d.roly, "oznamenia.telefony": ("notify.vzor_telefon",)},
                   asistentka=p.uprav(d.asistentka, oslovovanie=oslovovanie))


class Dom(p.Dom):
    """Dopĺňa odpovede služieb, ktoré spoločný pomocník nemá: pamäť, zoznam úloh a rozhovor."""

    def __init__(self, teraz=STREDA, stavy=None, *, d=None, moduly=("hlas", "pamat"), pocut=True, vedia=True, **k):
        self.pamat, self.mrtva = kp.Pamat(Sqlite()), False
        self.ulohy, self.bez_zoznamu, self.pocut = [], False, pocut
        self.povedal, self.napisal, self.rozhovor, self.otazky = [], [], None, []
        noc = {"input_datetime.redimo_domov_noc_od": "22:00:00", "input_datetime.redimo_domov_noc_do": "06:00:00"}
        # Že je zoznam spoločný, už doma vedia; povie to len prvé uloženie.
        pamat = {PAMAT: {"stav": "nic", "atributy": {"spolocne": True}}} if vedia else {}
        super().__init__(d or profil(), {JANA: "home", PETER: "home", ZOZNAM: "0", **noc, **pamat, **(stavy or {})}, teraz,
                         moduly=moduly, **k)
        self._viet = itertools.count()
        self._dalsia_veta()
        self.env.globals.update(as_local=lambda x: x.astimezone(self.teraz.tzinfo))

    def _akcia(self, k, premenne):
        sluzba = self.sablona(k["action"], premenne)
        nase = {"redimo_domov.pamat": self._pamat, "conversation.process": self._rozhovor,
                "todo.get_items": self._todo_citaj, "todo.add_item": self._todo_pridaj,
                "todo.update_item": self._todo_zmen, "todo.remove_item": self._todo_odober,
                "todo.remove_completed_items": lambda d: self.ulohy.__setitem__(slice(None), [
                    u for u in self.ulohy if u["status"] != "completed"])}
        if sluzba not in nase:
            yield from super()._akcia(k, premenne)
            return
        if sluzba.startswith("todo.") and self.bez_zoznamu:
            assert k.get("continue_on_error"), "chýbajúci zoznam nesmie zastaviť modul"
            return
        odpoved = nase[sluzba](self.sablona(k.get("data", {}), premenne))
        self.stavy[ZOZNAM]["stav"] = str(sum(u["status"] == "needs_action" for u in self.ulohy))
        if odpoved is None and sluzba == "redimo_domov.pamat":
            assert k.get("continue_on_error")
        elif "response_variable" in k:
            premenne[k["response_variable"]] = odpoved

    def _skript(self, entita, data):
        """Hlásenie a správa sa len zapíšu, či na ne modul čaká, alebo idú na pozadí."""
        if entita == "script.redimo_domov_napis":
            self._zacal("redimo_domov_napis")
            return {"hotovy": True, "odpoved": self.napisal.append(data["text"])}
        if entita == "script.redimo_domov_povedz" and self.pocut is not None:                  # None je skutočný skript povedz
            self._zacal("redimo_domov_povedz")
            return {"hotovy": True, "odpoved": self._povedz(data)}
        return super()._skript(entita, data)

    def _pamat(self, d):
        if self.mrtva:
            return None
        telo = json.loads(json.dumps(d["udaje"]))
        telo.pop("ucet", None)
        if ucet := getattr(self.env.globals.get("context"), "user_id", None):
            telo["ucet"] = ucet
        obsah = kp.POVELY[d["povel"]](self.pamat, telo)
        return {"content": obsah, "status": 200, "headers": {}}

    def _todo_citaj(self, d):
        chcem = [u for u in self.ulohy if u["status"] in d["status"]]
        return {ZOZNAM: {"items": [{k: h for k, h in u.items() if h is not None} for u in chcem]}}

    def pridaj(self, co, kedy=None, **ine):
        self.ulohy.append({"summary": co, "uid": f"u{len(self.ulohy) + 1}", "status": "needs_action",
                           "due": kedy.isoformat() if isinstance(kedy, datetime) else kedy, "description": None, **ine})
        self.stavy[ZOZNAM]["stav"] = str(len(self.ulohy))

    @staticmethod
    def _kedy(d):
        """Home Assistant prijme deň alebo čas; bez posunu ho berie ako miestny a vráti ho v pásme domu."""
        assert not {"due_date", "due_datetime"} <= set(d), "naraz smie byť len jedno"
        if "due_date" in d:
            return {"due": datetime.strptime(d["due_date"], "%Y-%m-%d").strftime("%Y-%m-%d")}
        if "due_datetime" not in d:
            return {}
        kedy = datetime.fromisoformat(d["due_datetime"])
        return {"due": (kedy.astimezone(PASMO) if kedy.tzinfo else kedy.replace(tzinfo=PASMO)).isoformat()}

    def _todo_pridaj(self, d):
        assert set(d) <= {"item", "description", "due_date", "due_datetime"}
        self.pridaj(str(d["item"]), self._kedy(d)["due"], description=d.get("description"))

    def _todo_zmen(self, d):
        assert set(d) <= {"item", "status", "description", "due_date", "due_datetime"}
        u = next(u for u in self.ulohy if u["uid"] == d["item"])
        u.update({k: h for k, h in d.items() if k in ("status", "description")}, **self._kedy(d))

    def _todo_odober(self, d):
        self.ulohy = [u for u in self.ulohy if u["uid"] not in d["item"]]

    def _povedz(self, d):
        ticho = self.states("input_boolean.redimo_domov_ticho") == "on" or not 6 <= self.teraz.hour < 22
        if self.pocut and not ticho:
            self.povedal.append(d["text"])
            self._zmen("sensor.redimo_domov_povedane", f"h{len(self.povedal)}", {"pocute": ["obyvacka"]})
            return {"povedane": True, "napisane": False}
        self.napisal.append(d["text"])
        return {"povedane": False, "napisane": True}

    def _rozhovor(self, d):
        self.otazky.append((d["agent_id"], d["text"]))
        return self.rozhovor and {"response": {"response_type": "action_done", "speech": {"plain": {"speech": self.rozhovor}}}}

    def _dalsia_veta(self):
        """Home Assistant dá každej vete človeka vlastný kontext, všetko, čo z nej vznikne, má ten istý."""
        self.env.globals["context"] = SimpleNamespace(id=f"veta{next(self._viet)}")

    def povedz(self, zamer, **sloty):
        self._dalsia_veta()
        return super().povedz(zamer, **sloty)

    def ai(self, skript, *, ta_ista_veta=False, **polia):
        """Skript, ako ho volá rozhovor: len s poľami, ktoré má v popise."""
        if not ta_ista_veta:
            self._dalsia_veta()
        beh = self._skript("script.redimo_domov_pamat_" + skript, polia)
        self._bez()
        return beh["odpoved"]

    def pripomen(self, co, **sloty):
        return self.povedz("RedimoDomovPamatPripomen", co=co, **sloty)

    def termin(self):
        """Kedy má zaznieť posledná pridaná pripomienka."""
        return self.ulohy[-1]["due"][:16].replace("T", " ")

    def otvorene(self):
        return [u["summary"] for u in self.ulohy if u["status"] == "needs_action"]


# --- pamäť --------------------------------------------------------------------------------------

def test_zapamata_si_a_najde():
    h = Dom()
    assert h.povedz("RedimoDomovPamatUloz", co="náhradné kľúče sú u susedov") == "Zapamätala som si: náhradné kľúče sú u susedov."
    assert h.povedz("RedimoDomovPamatHladaj", co="náhradné kľúče", uvod="kde je") == "Náhradné kľúče sú u susedov."
    assert h.povedz("RedimoDomovPamatUloz", co="náhradné kľúče sú u babky") == (
        "Zapamätala som si: náhradné kľúče sú u babky. Predtým som mala: náhradné kľúče sú u susedov.")
    assert h.povedz("RedimoDomovPamatUloz", co="náhradné kľúče sú u babky").startswith("To si už pamätám")
    assert h.povedz("RedimoDomovPamatZoznam") == "Pamätám si jednu vec: náhradné kľúče sú u babky."
    h.povedz("RedimoDomovPamatUloz", co="kľúče od auta sú v miske")
    assert h.povedz("RedimoDomovPamatHladaj", co="kľúče od bicykla", uvod="kde je") == (
        "Presne to neviem. Zapamätané mám len toto: kľúče od auta sú v miske; náhradné kľúče sú u babky.")
    assert h.povedz("RedimoDomovPamatHladaj", co="lyže", uvod="kde je") == "O tom nič zapamätané nemám."


@pytest.mark.parametrize("co, zaciatok", [
    ("heslo na wifi je modrá obloha", "Heslá, prístupové kódy ani PIN si nezapamätám. Počul by ich"),
    ("číslo karty je na zadnej strane", "Číslo karty si nezapamätám. Počul by ho"),
    ("rodné číslo Emy je v obálke", "Rodné číslo si nezapamätám. Počul by ho"), ("to", "Nerozumela som")])
def test_co_si_zapamatat_nesmie_povie_preco(co, zaciatok):
    h = Dom()
    odpoved = h.povedz("RedimoDomovPamatUloz", co=co)
    assert odpoved.startswith(zaciatok) and "modrá" not in odpoved and h.pamat.zoznam()["pocet"] == 0


def test_mrtva_pamat_nic_netvrdi():
    h = Dom(d=profil("tykanie"))
    h.mrtva = True
    for zamer, sloty in (("Uloz", {"co": "x je y"}), ("Hladaj", {"co": "x", "uvod": "kde je"}), ("Zabudni", {"co": "x"}),
                         ("Zoznam", {})):
        odpoved = h.povedz("RedimoDomovPamat" + zamer, **sloty)
        assert "neozýva" in odpoved and "Skús to o chvíľu." in odpoved


def test_zabudne_az_po_ano():
    h = Dom()
    for t in ("náhradné kľúče sú u susedov", "kľúče od auta sú v miske", "kotol je v pivnici"):
        h.povedz("RedimoDomovPamatUloz", co=t)
    assert h.povedz("RedimoDomovPamatZabudni", co="náhradné kľúče") == (
        "Zabudnem na toto: náhradné kľúče sú u susedov. Mám to naozaj zmazať?")
    assert h.pamat.zoznam()["pocet"] == 3
    h.cakaj(5)
    assert h.povedz("RedimoDomovPamatAno") == "Zabudla som na to." and h.pamat.zoznam()["pocet"] == 2
    assert h.povedz("RedimoDomovPamatAno") == "Teraz sa na nič nepýtam a nič som nezmazala."
    h.povedz("RedimoDomovPamatZabudni", co="kotol")
    h.cakaj(5)
    assert h.povedz("RedimoDomovPamatNie") == "Dobre, nechám to tak."
    h.cakaj(5)
    assert h.povedz("RedimoDomovPamatAno").startswith("Teraz sa na nič") and h.pamat.zoznam()["pocet"] == 2


def test_ai_bez_odpovede_cloveka_nic_nezmaze():
    h = Dom()
    h.povedz("RedimoDomovPamatUloz", co="kotol je v pivnici")
    h.ai("zabudni", co="kotol")
    h.cakaj(20)                                                         # premýšľala dlho, človeka sa však neopýtala
    assert not h.ai("potvrd", ta_ista_veta=True)["ok"] and h.pamat.zoznam()["pocet"] == 1
    assert h.ai("potvrd")["ok"] and h.pamat.zoznam()["pocet"] == 0      # odpovedal v ďalšej vete
    h.povedz("RedimoDomovPamatUloz", co="kotol je v pivnici")
    h.ai("zabudni", co="kotol")
    h.cakaj(130)
    assert not h.ai("potvrd")["ok"] and h.pamat.zoznam()["pocet"] == 1


def test_zabudni_nejasne_nic_neponukne():
    h = Dom()
    for i in range(4):
        h.povedz("RedimoDomovPamatUloz", co=f"kľúč číslo {i} otvára skrinku {i}")
    assert h.povedz("RedimoDomovPamatZabudni", co="kľúč") == "O tom viem štyri veci. Povedzte presnejšie, na čo mám zabudnúť."
    assert h.povedz("RedimoDomovPamatZabudni", co="kľúč od sejfu").startswith("Presne to zapamätané nemám. Podobné je len toto:")
    assert h.povedz("RedimoDomovPamatZabudni", co="lyže") == "O tom nič zapamätané nemám."
    h.cakaj(5)
    h.povedz("RedimoDomovPamatAno")
    assert h.pamat.zoznam()["pocet"] == 4 and h.states(PAMAT) == "nic"


def test_kde_su_moje_slova_nie_je_otazka_na_pamat():
    h = Dom(stavy={"conversation.kardea": "2026"})
    h.povedz("RedimoDomovPamatUloz", co="moje slovníky sú v skrini")
    for co in ("moje slová", "moje slova", "naše rozhovory"):
        assert h.povedz("RedimoDomovPamatHladaj", co=co, uvod="kde je") == h.povedz("RedimoDomovHlasSukromie")
    assert "vety, ktorým sama nerozumiem" in h.povedz("RedimoDomovHlasSukromie") and not h.otazky
    assert h.povedz("RedimoDomovPamatHladaj", co="moje slovníky", uvod="kde je") == "Moje slovníky sú v skrini."


def test_co_v_pamati_nie_je_ide_do_rozhovoru_len_ked_ho_dom_ma():
    h = Dom(stavy={"conversation.home_assistant": "2026", "conversation.kardea": "2026"})
    h.povedz("RedimoDomovPamatUloz", co="kotol je v pivnici")
    h.rozhovor = "V Paríži."
    assert h.povedz("RedimoDomovPamatHladaj", co="kotol", uvod="kde je") == "Kotol je v pivnici." and not h.otazky
    assert h.povedz("RedimoDomovPamatHladaj", co="Eiffelova veža", uvod="kde je") == "V Paríži."
    assert h.otazky == [("conversation.kardea", "kde je Eiffelova veža")]
    h.rozhovor = None                                                   # účet AI práve nejde
    assert h.povedz("RedimoDomovPamatHladaj", co="Eiffelova veža", uvod="kde je") == "O tom nič zapamätané nemám."
    bez = Dom(stavy={"conversation.home_assistant": "2026"})
    bez.povedz("RedimoDomovPamatHladaj", co="Eiffelova veža", uvod="kde je")
    assert not bez.otazky


# --- na kedy ------------------------------------------------------------------------------------

@pytest.mark.parametrize("teraz, sloty, termin", [
    (STREDA, {"den": "zajtra", "cas": "10:00"}, "2026-01-15 10:00"), (STREDA, {"cas": "10:00"}, "2026-01-14 22:00"),
    (STREDA, {"cas": "17:00", "minuta": 5}, "2026-01-14 17:05"), (STREDA, {"den": "zajtra", "cas": "03:00"}, "2026-01-15 15:00"),
    (STREDA, {"den": "zajtra", "cast": "rano"}, "2026-01-15 08:00"), (STREDA, {"den": "zajtra"}, "2026-01-15 09:00"),
    (STREDA, {"cast": "vecer"}, "2026-01-14 19:00"), (STREDA, {"cast": "vecer", "cas": "08:00"}, "2026-01-14 20:00"),
    (STREDA, {"den": "streda", "cas": "08:00"}, "2026-01-21 08:00"),
    (STREDA, {"den": "piatok", "cas": "06:30"}, "2026-01-16 06:30"),
    (STREDA, {"den": "piatok", "cas": "06:30", "cast": "vecer"}, "2026-01-16 18:30"),
    (STREDA, {"mesiac": 1, "den_mesiaca": 13, "cas": "10:00"}, "2027-01-13 10:00"),
    (STREDA, {"mesiac": 3, "den_mesiaca": 29, "cast": "obed"}, "2026-03-29 12:00"),
    (STREDA, {"minuty": 60}, "2026-01-14 11:00"), (STREDA, {"minuty": 2880}, "2026-01-16 10:00"),
    (STREDA.replace(hour=23), {"cas": "01:00"}, "2026-01-15 01:00"),
    (STREDA.replace(hour=1), {"den": "zajtra", "cas": "10:00"}, "2026-01-14 10:00"),
    (STREDA.replace(month=3, day=28), {"minuty": 1440}, "2026-03-29 10:00")])
def test_cas_pripomienky(teraz, sloty, termin):
    h = Dom(teraz)
    assert h.pripomen("zavolať lekárovi", **sloty).startswith("Dobre, ")
    assert h.termin() == termin


@pytest.mark.parametrize("sloty, veta", [
    ({"den": "zajtra", "cas": "10:00"}, "Dobre, zajtra o desiatej dopoludnia vám pripomeniem: zavolať lekárovi."),
    ({"den": "piatok", "cas": "19:30"}, "Dobre, v piatok o pol ôsmej večer vám pripomeniem: zavolať lekárovi."),
    ({"mesiac": 2, "den_mesiaca": 21},
     "Dobre, dvadsiateho prvého februára o deviatej dopoludnia vám pripomeniem: zavolať lekárovi."),
    ({"cas": "23:00"},
     "Dobre, dnes o jedenástej v noci vám pripomeniem: zavolať lekárovi. V noci nehovorím, preto to napíšem a poviem ráno."),
    ({}, "Na kedy? Povedzte napríklad: pripomeň mi zajtra o desiatej zavolať lekárovi."),
    ({"den": "dnes", "cas": "08:00", "cast": "rano"}, "Ten čas už bol alebo som mu nerozumela. Nič som si nepoznačila."),
    ({"mesiac": 2, "den_mesiaca": 30}, "Ten čas už bol alebo som mu nerozumela. Nič som si nepoznačila.")])
def test_odpoved_povie_cely_cas(sloty, veta):
    assert Dom().pripomen("zavolať lekárovi", **sloty) == veta


def test_cas_ktoremu_miestny_povel_nerozumie_dostane_rozhovor():
    h = Dom(stavy={"conversation.kardea": "2026"})
    h.rozhovor = "Dobre, pripomeniem vám to deň pred Vianocami."
    assert h.pripomen("deň pred Vianocami kúpiť kapra") == h.rozhovor
    assert h.otazky == [("conversation.kardea", "pripomeň mi deň pred Vianocami kúpiť kapra")]
    assert h.pripomen("kúpiť kapra", den="zajtra").startswith("Dobre, zajtra") and len(h.otazky) == 1
    h.rozhovor = "Kedy vám to mám pripomenúť?"                          # odpovedať na ňu by sa už nedalo
    assert h.pripomen("kúpiť kapra").startswith("Na kedy? Povedzte napríklad:")
    assert h.pripomen("zobrať lieky každý deň", cas="08:00").startswith("Nerozumela som, ako často.")
    assert h.pripomen("zavolať každému hosťovi", minuty=60).startswith("Dobre, dnes o jedenástej")


def test_ai_posiela_datum_a_cas_presne():
    h = Dom()
    assert h.ai("pripomen", co="zaplatiť poistku", datum="2026-02-03", cas="03:00")["ok"]
    assert h.termin() == "2026-02-03 03:00"
    assert not h.ai("pripomen", co="x", datum="budúci týždeň", cas="10:00")["ok"]
    assert "ako často" in h.ai("pripomen", co="každý deň zobrať lieky", cas="10:00")["veta"]
    h.bez_zoznamu = True
    assert h.pripomen("zavolať", minuty=5).startswith("Pripomienku sa mi nepodarilo uložiť.")


def test_o_chvilu_v_hodine_ktora_sa_na_jesen_opakuje():
    h = Dom(datetime(2026, 10, 25, 2, 50, tzinfo=PASMO))                 # prvých 2:50, o desať minút sa hodiny vrátia na druhú
    assert h.pripomen("vypnúť rúru", minuty=20).startswith("Dobre, dnes o druhej desať v noci vám pripomeniem: vypnúť rúru.")
    assert h.ulohy[0]["due"] == "2026-10-25T02:10:00+01:00"


# --- načas ----------------------------------------------------------------------------------------

def test_v_case_to_raz_povie_aj_napise():
    h = Dom()
    h.pripomen("vypnúť rúru", minuty=60)
    h.cakaj(59 * 60)
    assert not h.povedal and not h.napisal
    h.cakaj(5 * 60)
    assert h.povedal == h.napisal == ["Pripomínam: vypnúť rúru."] and h.otvorene() == []
    assert h.ulohy[0]["status"] == "completed"
    h.cakaj(20 * 3600)                                                  # o pol štvrtej ráno sa odškrtnuté odstránia
    assert h.ulohy == [] and len(h.povedal) == 1


def test_v_tichu_len_napise_a_raz():
    h = Dom(stavy={"input_boolean.redimo_domov_ticho": "on"})
    h.pripomen("vypnúť rúru", minuty=2)
    h.cakaj(10 * 60)
    assert h.napisal == ["Pripomínam: vypnúť rúru."] and not h.povedal and h.otvorene() == []


def test_ked_nikto_nie_je_doma_napise_a_povie_po_navrate():
    h = Dom(stavy={JANA: "not_home", PETER: "not_home"})
    h.pripomen("vyniesť smeti", minuty=5)
    h.pripomen("zavolať mame", minuty=6)
    h.cakaj(3 * 3600)
    assert h.napisal == ["Pripomínam: vyniesť smeti.", "Pripomínam: zavolať mame."] and not h.povedal
    assert h.otvorene() == ["vyniesť smeti", "zavolať mame"]
    h.zmen(JANA, "home")
    h.cakaj(60)
    assert not h.povedal                                                # ešte len vchádza do dverí
    h.cakaj(3 * 60)
    assert h.povedal == ["Kým nikto nebol doma, písala som pripomienku: vyniesť smeti; zavolať mame."]
    h.cakaj(3600)
    assert len(h.povedal) == 1 and len(h.napisal) == 2 and h.otvorene() == []


def test_navrat_v_noci_pocka_do_rana():
    h = Dom(STREDA.replace(hour=20), {JANA: "not_home", PETER: "not_home"})
    h.pripomen("vyniesť smeti", minuty=5)
    h.cakaj(3 * 3600)
    h.zmen(JANA, "home")
    h.cakaj(6 * 3600)
    assert not h.povedal and h.otvorene() == ["vyniesť smeti"]
    h.cakaj(2 * 3600)
    assert len(h.povedal) == 1 and len(h.napisal) == 1


def test_v_noci_napise_hned_a_rano_ju_este_povie():
    h = Dom(STREDA.replace(hour=21))
    h.pripomen("zobrať lieky", opak="d1||", cas="02:00", cast="noc")
    h.pripomen("vypnúť pec", minuty=120)
    h.cakaj(8 * 3600)
    assert h.napisal == ["Pripomínam: vypnúť pec.", "Pripomínam: zobrať lieky."] and not h.povedal
    assert h.otvorene() == ["zobrať lieky", "vypnúť pec"] and h.ulohy[1]["description"] == "Napísané, poviem ráno."
    h.cakaj(2 * 3600)
    assert h.povedal == ["V noci som písala pripomienku: vypnúť pec; zobrať lieky."] and len(h.napisal) == 2
    assert h.otvorene() == ["zobrať lieky"] and h.ulohy[0]["due"].startswith("2026-01-16T02:00")
    assert "poviem" not in h.ulohy[0]["description"]


def test_nocna_pripomienka_po_dlhom_vypadku_v_noci_zaznie_rano():
    h = Dom(STREDA.replace(hour=1, minute=50))
    h.pripomen("zobrať lieky", opak="d1||", cas="02:00", cast="noc")
    spi_do(h, STREDA.replace(hour=4, minute=30))
    h.cakaj(3 * 3600)
    assert h.napisal == ["Pripomínam neskoro, malo to byť dnes o druhej v noci: zobrať lieky."]
    assert h.povedal == ["V noci som písala pripomienku: zobrať lieky."]


@pytest.mark.parametrize("hodin, povie", [(1, True), (3, False)])
def test_po_restarte_zmeskanu_povie_alebo_len_napise(hodin, povie):
    h = Dom()
    h.pridaj("vyniesť smeti", STREDA - timedelta(hours=hodin))
    h.cakaj(3 * 60)
    kedy = {1: "deviatej", 3: "siedmej"}[hodin] + {1: " dopoludnia", 3: " ráno"}[hodin]
    veta = f"Pripomínam neskoro, malo to byť dnes o {kedy}: vyniesť smeti."
    assert h.napisal == [veta] and h.povedal == ([veta] if povie else []) and h.otvorene() == []


def test_neodskrtnuta_pripomienka_nezaznie_kazdu_minutu():
    h = Dom()
    h._todo_zmen = lambda d: None                                           # zoznam prestal prijímať zmeny
    h.pripomen("vypnúť rúru", minuty=1)
    h.cakaj(30 * 60)
    assert len(h.povedal) == len(h.napisal) == 1
    prazdny = Dom(stavy={JANA: "not_home", PETER: "not_home"})
    prazdny.pridaj("vypnúť rúru", STREDA, description="Napísané, poviem po návrate.")
    prazdny._todo_zmen = lambda d: None
    prazdny.zmen(JANA, "home")
    prazdny.cakaj(30 * 60)
    assert len(prazdny.povedal) == 1


def test_kazda_pripomienka_zaznie_aj_pride_raz_nech_skonci_chybou_hociktory_povel():
    vety = [f"Pripomínam: {co}." for co in ("vypnúť rúru", "zavolať mame", "zaliať kvety")]

    def dej():
        h = Dom()
        for i, veta in enumerate(vety):
            h.pridaj(veta[12:-1], STREDA + timedelta(minutes=2), **(
                {"description": "Opakuje sa každý deň od 14. 1. 2026."} if i == 1 else {}))
        h.cakaj(10 * 60)
        return h

    def slub(h, povel):
        # Zoznam sa nedá prečítať, niet čo povedať.
        if povel not in (("todo.get_items", ZOZNAM), ("script.redimo_domov_pamat_ulohy", None)):
            assert povel == ("script.redimo_domov_povedz", None) or h.povedal == vety, h.povedal
            assert povel == ("script.redimo_domov_napis", None) or h.napisal == vety, h.napisal
    p.kazdy_povel(dej, slub)


def nejde(h, *skripty):
    """Tieto skripty sa odteraz nespustia. Bez mena zase všetko funguje."""
    h.spadne = frozenset((f"script.redimo_domov_{s}", None) for s in skripty)


@pytest.mark.parametrize("doma", [True, False], ids=["doma", "po_navrate"])
def test_pripomienka_ktoru_nebolo_ako_povedat_sa_nestrati(doma):
    """Hlásenie ani správa sa nedajú spustiť. Pripomienka ostane v zozname, a keď to zase ide, príde raz."""
    h = Dom()
    h.pripomen("vypnúť rúru", minuty=1)
    if not doma:
        for t in (JANA, PETER):
            h.zmen(t, "not_home")
        h.cakaj(5 * 60)
        assert h.napisal == ["Pripomínam: vypnúť rúru."] and not h.povedal
        h.napisal.clear()
        h.zmen(JANA, "home")
    nejde(h, "povedz", "napis")
    h.cakaj(5 * 60)
    assert not h.povedal and not h.napisal and h.otvorene() == ["vypnúť rúru"]
    nejde(h)
    h.cakaj(30 * 60)
    assert len(h.povedal) == 1 and "vypnúť rúru" in h.povedal[0] and len(h.napisal) == int(doma) and h.otvorene() == []


@pytest.mark.parametrize("jednotky", ["hovoria", "mlcia", "unavailable"])
def test_pripomienka_pride_do_telefonu_raz_ci_ju_v_dome_pocut_alebo_nie(jednotky):
    def ohlas(h, e, _):
        if jednotky == "hovoria":
            h._zmen(e, "responding")
            h.naplanuj(4, lambda: h._zmen(e, "idle"))
    stav = "unavailable" if jednotky == "unavailable" else "idle"
    h = Dom(stavy={m.satelit: stav for m in p.vzor().miestnosti if m.satelit}, pocut=None,
            sluzby={"assist_satellite.announce": ohlas})
    h.pripomen("vypnúť rúru", minuty=1)
    h.cakaj(6 * 60)
    assert h.napisal.count("Pripomínam: vypnúť rúru.") == 1 and h.otvorene() == []
    assert bool(h.sluzby_volane("assist_satellite.announce")) is (stav == "idle")


def test_pripomienka_presunuta_na_neskor_zaznie_znova():
    h = Dom()
    h.pripomen("vypnúť rúru", minuty=1)
    h.cakaj(3 * 60)
    h.ulohy[0].update(status="needs_action", due=(h.teraz + timedelta(minutes=5)).isoformat())      # človek ju v aplikácii vrátil
    h.stavy[ZOZNAM]["stav"] = "1"
    h.cakaj(10 * 60)
    assert h.povedal == ["Pripomínam: vypnúť rúru."] * 2 and h.otvorene() == []


def test_pripomienka_pridana_v_aplikacii_bez_hodiny_plati_od_deviatej():
    h = Dom(STREDA.replace(hour=8, minute=50))
    h.pridaj("zaplatiť poistku", "2026-01-14")
    h.pridaj("raz kúpiť farbu")
    h.cakaj(9 * 60)
    assert not h.povedal
    h.cakaj(3 * 60)
    assert h.povedal == ["Pripomínam: zaplatiť poistku."] and h.otvorene() == ["raz kúpiť farbu"]


# --- prehľad a zrušenie ----------------------------------------------------------------------------

def test_prehlad_a_zrusenie_podla_slova():
    h = Dom()
    assert h.povedz("RedimoDomovPamatPripomienky") == "Nemáte žiadnu pripomienku."
    h.pripomen("zavolať lekárovi", den="zajtra", cas="10:00")
    assert h.povedz("RedimoDomovPamatPripomienky") == "Máte jednu pripomienku: zajtra o desiatej dopoludnia zavolať lekárovi."
    h.pripomen("vypnúť rúru", minuty=60)
    h.pripomen("objednať lyže", den="piatok", cas="18:00")
    assert h.povedz("RedimoDomovPamatPripomienky") == (
        "Máte tri pripomienky: dnes o jedenástej dopoludnia vypnúť rúru; zajtra o desiatej dopoludnia zavolať lekárovi; "
        "v piatok o šiestej večer objednať lyže.")
    assert h.povedz("RedimoDomovPamatZrusPripomienku", co="lekárke") == (
        "Zrušila som pripomienku: zajtra o desiatej dopoludnia zavolať lekárovi.")
    ostali = "vypnúť rúru, dnes o jedenástej dopoludnia; objednať lyže, v piatok o šiestej večer."
    assert h.povedz("RedimoDomovPamatZrusPripomienku", co="vianociach") == "Takú pripomienku nemám. Zapísané mám: " + ostali
    assert h.povedz("RedimoDomovPamatZrusPripomienku") == "Ktorú mám zrušiť? " + ostali
    assert h.otvorene() == ["vypnúť rúru", "objednať lyže"]


def test_slovo_ktore_sa_hladat_neda_nezmaze_jedinu_pripomienku():
    h = Dom()
    h.pripomen("zaplatiť poistku", den="zajtra")
    termin(h, "vývoz plastu", "d14||", den="piatok")
    for co in ("TV", "á"):
        assert h.povedz("RedimoDomovPamatZrusPripomienku", co=co).startswith("Takú pripomienku nemám. Zapísané mám: ")
        assert h.povedz("RedimoDomovPamatVopred", co=co, vopred=7).startswith("Taký domáci termín zapísaný nemám.")
    assert h.otvorene() == ["zaplatiť poistku", "vývoz plastu"]
    h.pripomen("vypnúť TV", den="zajtra")
    assert h.povedz("RedimoDomovPamatZrusPripomienku", co="TV").startswith("Zrušila som pripomienku: ")
    h.povedz("RedimoDomovPamatVynechaj", co="plast")
    del h.ulohy[1]
    assert h.povedz("RedimoDomovPamatZrusPripomienku", co="najbližšiu pripomienku").startswith("Zrušila som") and not h.ulohy


def test_vsetky_pripomienky_zrusi_az_po_ano():
    h = Dom(d=profil("tykanie"))
    for i, co in enumerate(("vypnúť rúru", "zavolať mame")):
        h.pripomen(co, minuty=60 + i)
    assert h.povedz("RedimoDomovPamatZrusPripomienku", vsetky="ano") == "Zruším dve pripomienky. Mám to naozaj urobiť?"
    h.cakaj(4)
    assert h.povedz("RedimoDomovPamatAno") == "Pripomienky sú zrušené." and h.otvorene() == []
    assert h.povedz("RedimoDomovPamatPripomienky") == "Nemáš žiadnu pripomienku."


# --- opakovanie a domáce termíny ------------------------------------------------------------------------

def cas(mesiac, den, hodina=10, minuta=0, rok=2026):
    return datetime(rok, mesiac, den, hodina, minuta, tzinfo=PASMO)


def termin(h, co, opak, **sloty):
    return h.povedz("RedimoDomovPamatTermin", co=co, opak=opak, **sloty)


def spi_do(h, kedy):
    """Dom bol vypnutý alebo sa dovtedy nič nedialo. Čas preskočí a ide sa odtiaľ."""
    h.teraz = kedy
    h.povedal.clear()
    h.napisal.clear()


def v_noci(h):
    """Nočné upratanie zoznamu."""
    spi_do(h, (h.teraz + timedelta(days=1)).replace(hour=3, minute=19))
    h.cakaj(3 * 60)


def test_odpad_kazdy_druhy_tyzden_pripomenie_vecer_vopred_aj_cez_koniec_roka():
    h = Dom(cas(12, 14))
    assert termin(h, "vývoz plastu", "d14||", den="streda") == (
        "Dobre, zapísala som si: vývoz plastu, každý druhý týždeň. Najbližšie je to v stredu, pripomeniem to večer vopred.")
    for vecer in (cas(12, 15), cas(12, 29), cas(1, 12, rok=2027), cas(1, 26, rok=2027)):
        spi_do(h, vecer.replace(hour=17, minute=58))
        assert not h.povedal
        h.cakaj(5 * 60)
        assert h.povedal == h.napisal == ["Pripomínam na zajtra: vývoz plastu."]
        # Kým termín neprešiel, dom na otázku povie ten zajtrajší, nie ďalší.
        assert h.povedz("RedimoDomovPamatKedy", co="plast", uvod="kedy je") == "Zajtra: vývoz plastu, každý druhý týždeň."
        h.cakaj(20 * 60)
        spi_do(h, vecer.replace(hour=9) + timedelta(days=1))
        h.cakaj(5 * 60)
        assert not h.povedal                                             # v ten deň sa už neopakuje
    v_noci(h)
    assert h.termin() == "2027-02-10"


@pytest.mark.parametrize("opak, sloty, terminy", [
    ("m12||", {"den_mesiaca": 29, "mesiac": 2}, ["2026-02-28", "2027-02-28", "2028-02-29", "2029-02-28"]),
    ("m1||", {"den_mesiaca": 31}, ["2026-01-31", "2026-02-28", "2026-03-31", "2026-04-30"]),
    ("m3||", {"den_mesiaca": 1}, ["2026-04-01", "2026-07-01"]), ("d28||", {"den": "piatok"}, ["2026-01-16", "2026-02-13"]),
    ("d14|streda|", {"den_mesiaca": 3, "mesiac": 1}, ["2026-01-21", "2026-02-04"]),            # párne stredy od 7. januára
    ("d14||", {"den_mesiaca": 6, "mesiac": 1}, ["2026-01-20"]), ("d7||", {}, ["2026-01-14", "2026-01-21"]),
    ("p||", {"den": "sobota"}, ["2026-01-19", "2026-01-20"])])
def test_terminy_v_kratkom_mesiaci_priestupnom_roku_a_z_dna_ktory_uz_bol(opak, sloty, terminy):
    h = Dom()
    assert termin(h, "revízia", opak, **sloty).startswith("Dobre, zapísala som si: revízia, ")
    for den in terminy:
        assert h.termin() == den
        assert h.povedz("RedimoDomovPamatVynechaj", co="revíziu").startswith("Dobre, tentoraz vynechám: revízia. Ďalší termín ")


def test_denna_pripomienka_zaznie_v_ten_isty_cas_aj_cez_zmenu_hodin():
    h = Dom(cas(3, 27))
    assert h.pripomen("zobrať lieky", opak="d1||", cas="08:00") == (
        "Dobre, každý deň vám pripomeniem: zobrať lieky. Najbližšie zajtra o ôsmej ráno.")
    for den in (28, 29, 30):
        spi_do(h, cas(3, den, 7, 58))
        h.cakaj(60)
        assert not h.povedal
        h.cakaj(4 * 60)
        assert h.povedal == ["Pripomínam: zobrať lieky."]
    assert h.ulohy[0]["due"] == "2026-03-31T08:00:00+02:00" and h.otvorene() == ["zobrať lieky"]


@pytest.mark.parametrize("sloty, ako, kedy", [
    ({"opak": "d7|pondelok|", "cas": "07:00", "cast": "vecer"}, "týždeň", "v pondelok o siedmej večer"),
    ({"opak": "d7|streda|", "cas": "06:00"}, "týždeň", "dvadsiateho prvého januára o šiestej ráno"),
    ({"opak": "d7|streda|", "cas": "05:00"}, "týždeň", "dnes o piatej popoludní"),
    ({"opak": "d1||rano"}, "deň", "zajtra o ôsmej ráno"),
    ({"opak": "p||", "den": "sobota", "cas": "10:00"}, "pracovný deň", "v pondelok o desiatej dopoludnia"),
    ({"opak": "m1||", "den_mesiaca": 1}, "mesiac", "prvého februára o deviatej dopoludnia")])
def test_opakovana_pripomienka_povie_kedy_zaznie_prvy_raz(sloty, ako, kedy):
    assert Dom().pripomen("x", **sloty) == f"Dobre, každý {ako} vám pripomeniem: x. Najbližšie {kedy}."


def test_dom_bol_vypnuty_povie_len_posledny_zmeskany_termin():
    h = Dom()
    h.pripomen("vyniesť smeti", opak="d7|pondelok|", cas="19:00")
    h.pripomen("zobrať lieky", opak="d1||", cas="08:00")
    termin(h, "vývoz plastu", "d14||", den="piatok")
    termin(h, "mama", "m12||", pripona="má narodeniny", den_mesiaca=3, mesiac=2)
    spi_do(h, cas(2, 5, 9, 30))                                          # vo štvrtok po troch týždňoch, plast odviezli v piatok
    h.cakaj(10 * 60)
    assert h.napisal == ["Pripomínam neskoro, malo to byť druhého februára o siedmej večer: vyniesť smeti.",
                         "Pripomínam neskoro, malo to byť tretieho februára: mama má narodeniny.",
                         "Pripomínam neskoro, malo to byť dnes o ôsmej ráno: zobrať lieky."] and h.povedal == h.napisal[2:]
    spi_do(h, cas(2, 5, 20))                                             # večer pred odpadom bol dom ešte vypnutý
    h.cakaj(5 * 60)
    assert h.povedal == h.napisal == []
    v_noci(h)
    assert [u["due"][:10] for u in h.ulohy] == ["2026-02-09", "2026-02-06", "2026-02-13", "2027-02-03"]


def test_termin_zmeskany_vecer_pocka_v_noci_na_rano():
    h = Dom()
    termin(h, "vývoz plastu", "d14||", den="piatok")
    for hodina in (23, 5):
        spi_do(h, cas(1, 15 + (hodina == 5), hodina, 50))
        h.cakaj(5 * 60)
        assert not h.povedal and not h.napisal
    h.cakaj(20 * 60)
    assert h.povedal == h.napisal == ["Pripomínam na dnes: vývoz plastu."]


def test_termin_ktory_nikto_nepocul_povie_po_navrate_len_kym_ma_zmysel():
    for navrat, povie in ((cas(1, 15, 20), True), (cas(1, 17), False)):
        h = Dom(stavy={JANA: "not_home", PETER: "not_home"})
        termin(h, "vývoz plastu", "d14||", den="piatok")
        spi_do(h, cas(1, 15, 17, 58))
        h.cakaj(5 * 60)
        assert h.napisal == ["Pripomínam na zajtra: vývoz plastu."] and not h.povedal
        spi_do(h, navrat)
        h.cakaj(3 * 60)
        h.zmen(JANA, "home")
        h.cakaj(20 * 60)
        assert h.povedal == (["Kým nikto nebol doma, písala som pripomienku: vývoz plastu."] if povie else []) and not h.napisal
        assert "po návrate" not in h.ulohy[0]["description"] and h.termin() == ("2026-01-16" if povie else "2026-01-30")


def test_narodeniny_rano_a_ked_clovek_chce_aj_tyzden_vopred():
    h = Dom()
    assert termin(h, "mama", "m12||", pripona="má narodeniny", den_mesiaca=5, mesiac=2).endswith(
        "mama má narodeniny, každý rok. Najbližšie je to piateho februára, pripomeniem to v ten deň ráno.")
    termin(h, "Petra", "m12||", predpona="narodeniny", den_mesiaca=20, mesiac=1)
    assert h.povedz("RedimoDomovPamatVopred", co="narodeniny", vopred=7) == (
        "Dobre, týždeň vopred a ešte v ten deň ráno pripomeniem: narodeniny Petra; mama má narodeniny.")
    h.cakaj(5 * 60)
    assert not h.povedal                                                 # Peter ich má o šesť dní, týždeň vopred už bol
    for den, veta in ((cas(1, 29), "vopred, piateho februára"), (cas(2, 5), "na dnes")):
        spi_do(h, den.replace(hour=8, minute=58))
        h.cakaj(20 * 60)
        assert [v for v in h.povedal if "mama" in v] == [f"Pripomínam {veta}: mama má narodeniny."]
    assert h.povedz("RedimoDomovPamatKedy", co="mama", druh="narodeniny", uvod="kedy má") == (
        "Dnes: mama má narodeniny, každý rok.")
    assert h.povedz("RedimoDomovPamatVopred", co="odpad", vopred="vecer").startswith("Taký domáci termín zapísaný nemám.")


def test_otazka_kto_ma_dnes_narodeniny_nie_je_novy_termin():
    h = Dom()
    termin(h, "mama", "m12||", pripona="má narodeniny", den_mesiaca=5, mesiac=2)
    assert termin(h, "kto", "m12||", pripona="má narodeniny", den="dnes") == "Piateho februára: mama má narodeniny, každý rok."
    assert termin(h, "Kto", "m12||", pripona="má sviatok", den="dnes") == "O tom nič zapísané nemám."
    assert [u["summary"] for u in h.ulohy] == ["mama má narodeniny"]


def test_jedno_opakovanie_sa_vynecha_cele_sa_zrusi_az_po_ano():
    h = Dom()
    termin(h, "vývoz plastu", "d14||", den="piatok")
    assert h.povedz("RedimoDomovPamatVynechaj", co="plast") == (
        "Dobre, tentoraz vynechám: vývoz plastu. Ďalší termín je tridsiateho januára.")
    for den, hodina in ((15, 17), (16, 8)):
        spi_do(h, cas(1, den, hodina, 58))
        h.cakaj(5 * 60)
        assert not h.povedal
    assert h.termin() == "2026-01-30"
    assert h.povedz("RedimoDomovPamatZrusPripomienku", co="plaste").startswith(
        "Zruším to celé: vývoz plastu, každý druhý týždeň. Mám to naozaj urobiť? Keď chcete vynechať len najbližší termín, ")
    assert h.otvorene() == ["vývoz plastu"]
    h.cakaj(5)
    assert h.povedz("RedimoDomovPamatAno") == "Pripomienky sú zrušené." and not h.ulohy
    assert h.povedz("RedimoDomovPamatVynechaj", co="plast") == "Takú opakovanú pripomienku nemám."


def test_opakovana_pripomienka_odskrtnuta_v_aplikacii_nezmizne():
    h = Dom()
    termin(h, "vývoz plastu", "d14||", den="piatok")
    h.pripomen("zavolať mame", den="zajtra", cas="10:00")
    for u in h.ulohy:
        u["status"] = "completed"
    h.zmen(ZOZNAM, "0")
    h.cakaj(5)
    assert h.otvorene() == ["vývoz plastu"] and h.ulohy[0]["due"] == "2026-01-30"
    v_noci(h)
    assert [u["summary"] for u in h.ulohy] == ["vývoz plastu"]
    # Keď sa ju presunúť nepodarí, nočné upratanie ju nezmaže.
    h.ulohy[0]["status"], h._todo_zmen = "completed", lambda d: None
    v_noci(h)
    assert [u["summary"] for u in h.ulohy] == ["vývoz plastu"]


def test_ten_isty_termin_sa_len_upravi_a_poznamka_cloveka_ostane():
    h = Dom()
    termin(h, "vývoz plastu", "d14||", den="piatok")
    termin(h, "vývoz plastu", "d7||", den="stvrtok")
    assert len(h.ulohy) == 1 and h.termin() == "2026-01-15" and "každý týždeň od 15. 1. 2026." in h.ulohy[0]["description"]
    h.ulohy[0]["description"] += " Číslo zmluvy je v zakladači."
    h.ulohy[0]["due"] = "2026-01-17"                                      # tento týždeň ho človek v aplikácii posunul na sobotu
    spi_do(h, cas(1, 16, 17, 58))
    h.cakaj(5 * 60)
    assert h.povedal == ["Pripomínam na zajtra: vývoz plastu."] and "Číslo zmluvy je v zakladači." in h.ulohy[0]["description"]
    spi_do(h, cas(1, 17))
    v_noci(h)
    assert h.termin() == "2026-01-22"                                     # ďalší je zase vo štvrtok


def test_poznamka_ktorej_dom_nerozumie_nic_nepokazi():
    h = Dom()
    h.pridaj("vývoz skla", STREDA + timedelta(minutes=2), description="Opakuje sa raz za čas od 1. 1. 2026.")
    h.pridaj("vývoz papiera", STREDA + timedelta(minutes=2),
             description="Opakuje sa každý týždeň od 99. 99. 2026. Naposledy 88. 8. 2026 99:99.")
    h.cakaj(5 * 60)
    assert h.povedal == ["Pripomínam: vývoz skla.", "Pripomínam: vývoz papiera."] and h.otvorene() == ["vývoz papiera"]
    assert h.ulohy[1]["due"].startswith("2026-01-21T10:02")


def test_ranny_prehlad_povie_domaci_termin_a_o_deviatej_sa_neopakuje():
    h = Dom(cas(2, 4), moduly=("hlas", "pamat", "rano_vecer"))
    termin(h, "mama", "m12||", pripona="má narodeniny", den_mesiaca=5, mesiac=2)
    termin(h, "vývoz plastu", "d14||", den="stvrtok")
    spi_do(h, cas(2, 5, 7))
    h.povedz("RedimoDomovPamatPripomienky")
    ranne = h.povedz("RedimoDomovRanoVecerRano")
    assert ranne.count("Na dnes máte pripomienky v telefóne.") == 1
    assert "mama" not in ranne and "narodeniny" not in ranne and "plast" not in ranne
    spi_do(h, cas(2, 5, 8, 58))
    h.cakaj(10 * 60)
    assert not [v for v in h.povedal if "mama" in v]
    assert "mama" not in h.povedz("RedimoDomovRanoVecerZopakuj") and h.ulohy[0]["due"] == "2026-02-05"
    v_noci(h)
    assert h.ulohy[0]["due"] == "2027-02-05"


def test_neulozenu_zmenu_nepotvrdi():
    """Zoznam zmenu neprijal, stará séria v ňom však ostala. Odpoveď hovorí o tom, čo v ňom naozaj je."""
    h = Dom()
    termin(h, "vývoz plastu", "d14||", den="piatok")
    termin(h, "mama", "m12||", pripona="má narodeniny", den_mesiaca=5, mesiac=2)
    h.pripomen("poliať kvety", opak="d1||", cas="08:00")
    pred, povodna, h._todo_zmen = json.dumps(h.ulohy), h._todo_zmen, lambda d: None
    assert termin(h, "vývoz plastu", "d7||", den="piatok").startswith("Termín sa mi nepodarilo uložiť.")
    assert h.pripomen("poliať kvety", opak="d7||", den="zajtra", cas="08:00").startswith("Pripomienku sa mi nepodarilo uložiť.")
    assert h.povedz("RedimoDomovPamatVopred", co="narodeniny", vopred=7) == (
        "Zmenu sa mi nepodarilo uložiť: mama má narodeniny. Skúste to o chvíľu.")
    assert json.dumps(h.ulohy) == pred
    h._todo_zmen = povodna
    assert termin(h, "vývoz plastu", "d7||", den="piatok").startswith("Dobre, zapísala som si: vývoz plastu, každý týždeň.")
    assert h.povedz("RedimoDomovPamatVopred", co="narodeniny", vopred=7).startswith("Dobre, týždeň vopred")


ZIMNE = "input_boolean.redimo_domov_pamat_sezona_zimne_pneumatiky"


def test_sezonnu_pracu_potvrdi_az_ked_je_v_zozname():
    h = Dom()
    h.bez_zoznamu = True
    assert h.povedz("RedimoDomovPamatSezona", praca="zimne_pneumatiky") == "Prácu sa mi nepodarilo zapísať. Skúste to o chvíľu."
    h.cakaj(5)
    assert h.states(ZIMNE) == "off"
    h.bez_zoznamu = False
    assert h.povedz("RedimoDomovPamatSezona", praca="zimne_pneumatiky").startswith("Dobre, každý rok vám pripomeniem: ")
    assert h.states(ZIMNE) == "on" and h.otvorene() == ["prezuť auto na zimné pneumatiky"]


def test_sezonnu_pracu_si_vyberie_clovek():
    h = Dom()
    assert all(v is False for e, v in p.nacitane()["pamat"].nastavenia if e.startswith("input_boolean."))
    ponuka = h.povedz("RedimoDomovPamatSezonne")
    assert ponuka.startswith("Ešte viem pripomenúť: prezuť auto na zimné pneumatiky; ") and "Každý rok vám" not in ponuka
    h.cakaj(20 * 60)
    assert not h.povedal and not h.ulohy                                 # sám sa s tým nevnucuje
    assert h.povedz("RedimoDomovPamatSezona", praca="zimne_pneumatiky") == (
        "Dobre, každý rok vám pripomeniem: prezuť auto na zimné pneumatiky.")
    h.cakaj(5)
    assert [(u["summary"], u["due"]) for u in h.ulohy] == [("prezuť auto na zimné pneumatiky", "2026-11-01")]
    assert h.povedz("RedimoDomovPamatSezonne").startswith("Každý rok vám pripomínam: prezuť auto na zimné pneumatiky. Ešte viem")
    h.zmen(ZIMNE, "off")
    h.cakaj(5)
    assert not h.ulohy
    h.zmen(ZIMNE, "on")
    h.cakaj(5)
    h.ulohy.clear()                                                       # človek ju zmazal v aplikácii
    v_noci(h)
    assert h.states(ZIMNE) == "off" and not h.ulohy


# --- komu zoznam patrí ----------------------------------------------------------------------------------

SPOLOCNE = "Pripomienky sú spoločné pre celú domácnosť, opýtať sa na ne môže každý, kto je doma."


@pytest.mark.parametrize("prve", [
    lambda h: h.pripomen("zavolať lekárovi", den="zajtra"), lambda h: termin(h, "vývoz plastu", "d14||", den="piatok"),
    lambda h: h.povedz("RedimoDomovPamatSezona", praca="komin"), lambda h: h.ai("pripomen", co="zavolať", minut=60)["veta"]])
def test_ze_su_pripomienky_spolocne_povie_raz_pri_prvom_ulozeni(prve):
    h = Dom(vedia=False)
    h.bez_zoznamu = True
    assert SPOLOCNE not in prve(h)                                       # nič sa neuložilo
    h.bez_zoznamu = False
    assert prve(h).endswith(". " + SPOLOCNE) and SPOLOCNE not in prve(h)
    h.zmen(ZOZNAM, "9")
    h.cakaj(3600)
    assert not [v for v in h.napisal + h.povedal if SPOLOCNE in v]


@pytest.mark.parametrize("ako", ["zoznam", "prepinac"])
def test_kto_prvu_pripomienku_zapise_v_aplikacii_dostane_spravu(ako):
    h = Dom(STREDA.replace(hour=23), vedia=False)
    if ako == "zoznam":
        h.pridaj("zaplatiť poistku", "2026-01-20")
    else:
        h.zmen("input_boolean.redimo_domov_pamat_sezona_komin", "on")
    h.zmen(ZOZNAM, "2")
    h.cakaj(60)
    assert h.napisal == []                                               # v noci nikoho nebudí
    h.cakaj(10 * 3600)
    for pocet in "121":
        h.zmen(ZOZNAM, pocet)
        h.cakaj(60)
    assert h.napisal == [SPOLOCNE] and SPOLOCNE not in h.pripomen("zavolať", minuty=60)


def test_komu_zoznam_neodpovie_ten_z_neho_nic_nepocuje_ani_nezmeni():
    """Účtu hosťa a dieťaťa ho odmietne Home Assistant (test_ha_clenovia.py)."""
    h = Dom()
    h.pripomen("objednať sa k onkológovi", den="zajtra", cas="10:00")
    h.bez_zoznamu = True
    for zamer, sloty in (("Pripomienky", {}), ("Kedy", {"co": "onkológ", "uvod": "kedy je"}), ("ZrusPripomienku", {}),
                         ("ZrusPripomienku", {"vsetky": "ano"}), ("Ano", {}), ("Vynechaj", {"co": "onkológ"}),
                         ("Vopred", {"co": "onkológ", "vopred": 7})):
        assert "objednať" not in h.povedz("RedimoDomovPamat" + zamer, **sloty)
    assert h.otvorene() == ["objednať sa k onkológovi"]


# --- čo AI smie a čo o sebe modul nechá --------------------------------------------------------------

def test_ai_dostane_len_pamat_a_nic_ine_mimo_domu():
    balik, _ = p.vypln(p.bohata(), "pamat", ("hlas", "pamat"))
    skripty = {f"script.{k}": v for k, v in balik["script"].items()}
    for s in p.nacitane()["pamat"].pre_ai:
        km._over_pre_ai(s, skripty)
    assert "script.redimo_domov_pamat_zoznam" not in p.nacitane()["pamat"].pre_ai           # celý obsah naraz AI nedostane
    for iny in ("rest_command.redimo_domov_pamat_ina", "rest_command.cudzi", "shell_command.redimo_domov_pamat"):
        with pytest.raises(km.ChybaModulu, match=iny.split(".")[0]):
            km._over_pre_ai("script.x", {"script.x": {"sequence": [{"action": iny}]}})


def test_obsah_neostane_v_zazname_behu_ani_v_stave():
    balik, _ = p.vypln(p.bohata(), "pamat", ("hlas", "pamat"))
    bez = {"redimo_domov_pamat_nechaj"}
    assert all(s["trace"]["stored_traces"] == 0 for m, s in balik["script"].items() if m not in bez)
    h = Dom()
    h.povedz("RedimoDomovPamatUloz", co="kotol je v pivnici")
    h.povedz("RedimoDomovPamatZabudni", co="kotol")
    assert "pivnic" not in json.dumps(h.stavy[PAMAT]["atributy"], ensure_ascii=False)


@pytest.mark.parametrize("stav, veta", [
    ("home", "Jana je doma."), ("not_home", "Jana nie je doma."), ("Práca", "Jana nie je doma. Miesto: Práca."),
    ("unknown", "Neviem, kde je Jana.")])
def test_kde_je_clovek_nehlada_v_pamati(stav, veta):
    h = Dom(stavy={"person.vzor_jana": {"stav": stav, "atributy": {"friendly_name": "Jana"}}})
    assert h.povedz("RedimoDomovPamatOsoba", name="Jana") == veta


def test_token_je_len_v_module_pamat(monkeypatch):
    monkeypatch.setattr(km, "token_pamate", lambda: "vzorovy-token")
    moduly = km.nacitaj_moduly()
    for id_ in moduly:
        text = km.vypln_modul(moduly[id_], p.bohata(), tuple(moduly), p.HLAS)[0][km.cesty(id_)["balik"]]
        assert ("vzorovy-token" in text) is (id_ == "pamat")
    text = km.vypln_modul(moduly["pamat"], p.bohata(), ("hlas", "pamat"), p.HLAS)[0][km.cesty("pamat")["balik"]]
    povel = km.nacitaj_yaml(text, "pamat")["rest_command"]["redimo_domov_pamat"]
    assert povel["url"] == "http://192.0.2.20:4010/{{ povel }}" and povel["headers"] == {"Authorization": "Bearer vzorovy-token"}


HLAVICKA, IKONA = '[[ ("Bearer " ~ token_pamate) | y ]]', "icon: mdi:brain"


@pytest.mark.parametrize("zmeny, smie", [
    ({"timeout: 8": "timeout: 15"}, True),
    ({'url: "http://[[ profil.adresa("mozog") ]]:4010': 'url: "http://192.0.2.9'}, False),
    ({IKONA: "icon: [[ token_pamate | y ]]"}, False),
    ({IKONA: "icon: [[ token_pamate | y ]]", HLAVICKA: '"Bearer \\x54' + km.MIESTO_TOKENU[1:] + '"'}, False)])
def test_uprava_pamate_token_nevidi_a_inam_ho_neposle(tmp_path, monkeypatch, zmeny, smie):
    vstupy, oddelene = [], km.kardea_vetva._oddelene
    monkeypatch.setattr(km, "token_pamate", lambda: "vzorovy-token")
    monkeypatch.setattr(km.kardea_vetva, "ODDELENE", [])
    monkeypatch.setattr(km.kardea_vetva, "_oddelene", lambda prikaz, vstup: vstupy.append(vstup) or oddelene(prikaz, vstup))
    shutil.copytree(km.MODULY / "pamat", tmp_path / "moduly" / "pamat")
    sablona = km.zaloz_upravu("pamat", tmp_path) / "balicek.yaml.tpl"
    text = sablona.read_text(encoding="utf-8")
    for co, cim in zmeny.items():
        assert text.count(co) == 1
        text = text.replace(co, cim)
    sablona.write_text(text, encoding="utf-8")
    modul = km.nacitaj_moduly(tmp_path / "moduly")["pamat"]
    if smie:
        balik = km.vypln_modul(modul, p.vzor(), ("hlas", "pamat"))[0][km.cesty("pamat")["balik"]]
        sluzba = km.nacitaj_yaml(balik, "pamat")["rest_command"]["redimo_domov_pamat"]
        assert sluzba["headers"] == {"Authorization": "Bearer vzorovy-token"} and sluzba["timeout"] == 15
    else:
        with pytest.raises(km.ChybaDoplnku, match="token pamäte smie ísť len") as e:
            km.vypln_modul(modul, p.vzor(), ("hlas", "pamat"))
        assert "vzorovy-token" not in str(e.value)
    assert vstupy and not any(b"vzorovy-token" in v for v in vstupy)


# --- vety: ktorý výklad Home Assistant naozaj použije --------------------------------------------------

@pytest.fixture(scope="module")
def rozumie():
    pytest.importorskip("hassil")
    from hassil.intents import Intents, TextSlotList
    from hassil.recognize import recognize_ranked
    from home_assistant_intents import get_intents
    from hassil.util import merge_dict
    vety = get_intents("sk")
    nase = p.vypln(p.bohata(), "pamat")[1]
    for z in nase["intents"].values():
        for d in z["data"]:
            d["metadata"] = {"hass_custom_sentence": True}
    merge_dict(vety, nase)
    zamery = Intents.from_dict(vety)
    mena = {"area": {"Kuchyňa": ""}, "floor": {"Prízemie": ""}, "name": {"Lampa": "light", "Jana": "person"}}
    mena = {k: TextSlotList.from_tuples([(m, m, {"domain": d}) for m, d in v.items()], allow_template=False)
            for k, v in mena.items()}

    def rozumie(veta):
        r = next(iter(recognize_ranked(veta, zamery, slot_lists=mena, language="sk", best_metadata_key="hass_custom_sentence",
                                       best_slot_name="name")), None)
        return SimpleNamespace(zamer=r and r.intent.name, sloty={k: e.value for k, e in r.entities.items()} if r else {})
    return rozumie


@pytest.mark.parametrize("veta, sloty", [
    ("pripomeň mi zajtra o desiatej zavolať lekárovi", {"den": "zajtra", "cas": "10:00", "co": "zavolať lekárovi"}),
    ("pripomeň mi zavolať lekárovi zajtra o desiatej", {"den": "zajtra", "cas": "10:00", "co": "zavolať lekárovi"}),
    ("zajtra o desiatej mi pripomeň zavolať lekárovi", {"den": "zajtra", "cas": "10:00", "co": "zavolať lekárovi"}),
    ("pripomeň mi o 10:30 vyniesť smeti", {"cas": "10:00", "minuta": 30, "co": "vyniesť smeti"}),
    ("pripomeň mi zajtra o 10:00 vyniesť smeti", {"den": "zajtra", "cas": "10:00", "minuta": 0, "co": "vyniesť smeti"}),
    ("pripomeň mi vyniesť smeti o 9:00", {"cas": "09:00", "minuta": 0, "co": "vyniesť smeti"}),
    ("pripomeň mi o pol siedmej večer zapnúť práčku", {"cas": "06:30", "cast": "vecer", "co": "zapnúť práčku"}),
    ("pripomeň nám v piatok ráno že máme zaplatiť školu", {"den": "piatok", "cast": "rano", "co": "zaplatiť školu"}),
    ("pripomeň mi o päť minút vypnúť vodu", {"minuty": 5, "co": "vypnúť vodu"}),
    ("pripomeň mi o 5 minút vypnúť vodu", {"minuty": 5, "co": "vypnúť vodu"}),
    ("pripomeň mi za dve hodiny zobrať lieky", {"minuty": 120, "co": "zobrať lieky"}),
    ("pripomeň mi zobrať lieky o hodinu", {"minuty": 60, "co": "zobrať lieky"}),
    ("pripomeň mi 15. januára zaplatiť poistku", {"den_mesiaca": 15, "mesiac": 1, "co": "zaplatiť poistku"}),
    ("pripomeň mi dvadsiateho prvého marca o ôsmej narodeniny",
     {"den_mesiaca": 21, "mesiac": 3, "cas": "08:00", "co": "narodeniny"}),
    ("pripomeň mi o týždeň vrátiť knihu", {"minuty": 10080, "co": "vrátiť knihu"}),
    ("pripomeň mi že zajtra o desiatej mám zubára", {"den": "zajtra", "cas": "10:00", "co": "zubára"}),
    ("pripomeň mi zavolať mame", {"co": "zavolať mame"}),
    ("o hodinu vypni rúru", {"minuty": 60, "co": "vypnúť rúru"}),
    ("vypni sporák o 20 minút", {"minuty": 20, "co": "vypnúť sporák"})])
def test_cas_sa_z_vety_vyberie_cely(rozumie, veta, sloty):
    r = rozumie(veta)
    assert r.zamer == "RedimoDomovPamatPripomen" and r.sloty == sloty


@pytest.mark.parametrize("veta, zamer, sloty", [
    ("každý druhý týždeň v stredu mi pripomeň umyť auto", "Pripomen", {"opak": "d14||", "den": "streda", "co": "umyť auto"}),
    ("pripomeň mi každý pondelok o siedmej večer vyniesť smeti", "Pripomen",
     {"opak": "d7|pondelok|", "cas": "07:00", "cast": "vecer", "co": "vyniesť smeti"}),
    ("pripomeň mi zaplatiť nájom každý mesiac pätnásteho", "Pripomen", {"opak": "m1||", "den_mesiaca": 15, "co": "zaplatiť nájom"}),
    ("plast vyvážajú každú druhú stredu od pätnásteho januára", "Termin",
     {"predpona": "vyvážajú", "co": "plast", "opak": "d14|streda|", "den_mesiaca": 15, "mesiac": 1}),
    ("narodeniny mamy sú piateho mája", "Termin",
     {"predpona": "narodeniny", "co": "mamy", "den_mesiaca": 5, "mesiac": 5, "opak": "m12||"}),
    ("pripomeň mi narodeniny mamy dva týždne vopred", "Vopred", {"co": "narodeniny mamy", "vopred": 14}),
    ("vývoz plastu mi pripomeň až ráno", "Vopred", {"co": "vývoz plastu", "vopred": "rano"}),
    ("plast tento týždeň nebude", "Vynechaj", {"co": "plast"}),
    ("kedy má mama narodeniny", "Kedy", {"co": "mama", "druh": "narodeniny", "uvod": "kedy má"}),
    ("pripomínaj mi čistenie komína", "Sezona", {"praca": "komin"})])
def test_opakovanie_a_terminy_z_vety(rozumie, veta, zamer, sloty):
    r = rozumie(veta)
    assert r.zamer == "RedimoDomovPamat" + zamer and r.sloty == sloty


@pytest.mark.parametrize("veta, zamer, co", [
    ("zapamätaj si, že náhradné kľúče sú u susedov", "Uloz", "náhradné kľúče sú u susedov"),
    ("kam sme dali lyže", "Hladaj", "lyže"), ("čo vieš o kotle", "Hladaj", "kotle"),
    ("kde je Jana", "Osoba", None), ("kde je lampa", "Hladaj", "lampa"),
    ("zabudni na náhradné kľúče", "Zabudni", "náhradné kľúče"),
    ("zabudni na to", "Nie", None), ("áno", "Ano", None), ("nie", "Nie", None), ("čo si pamätáš", "Zoznam", None),
    ("zruš pripomienku o lekárovi", "ZrusPripomienku", "lekárovi"), ("zruš pripomienku", "ZrusPripomienku", None)])
def test_vyber_zameru(rozumie, veta, zamer, co):
    r = rozumie(veta)
    assert r.zamer == "RedimoDomovPamat" + zamer and r.sloty.get("co") == co


@pytest.mark.parametrize("veta", ["o hodinu vypni svetlo v kuchyni", "nastav časovač na dvadsať minút", "koľko je hodín",
                                  "pridaj mlieko na nákupný zoznam", "zruš časovač"])
def test_povely_home_assistanta_nechava(rozumie, veta):
    assert rozumie(veta).zamer.startswith("Hass")
