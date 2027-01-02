"""Modul samokontrola: čo dom o sebe povie z toho, čo mu poslali kontroly zvonka."""
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from testy import pomoc_moduly as p

PASMO = ZoneInfo("Europe/Bratislava")
STREDA = datetime(2026, 1, 14, 15, 10, tzinfo=PASMO)
STRAZ, AI = "input_boolean.redimo_domov_samokontrola_hlas", "input_boolean.redimo_domov_samokontrola_ai"


def dom(teraz=STREDA, **k):
    return p.Dom(teraz=teraz, moduly=("hlas", "samokontrola"), **k)


def hlasenie(d, nejde=None, pred=0):
    """Správa strážcu hlasu; nejde = {vec: (meno, pred koľkými minútami to prestalo ísť)}."""
    teraz = int(d.teraz.timestamp())
    nejde = {k: {"co": co, "od": teraz - m * 60, "dovod": "neodpovedá"} for k, (co, m) in (nejde or {}).items()}
    d._udalost("redimo_domov_samokontrola_zapis", {"hlas": {"cas": teraz - pred * 60, "opravene": [], "nejde": nejde}})
    d._bez()


def odpoved(d):
    return d.povedz("RedimoDomovSamokontrolaStav")


@pytest.mark.parametrize("nejde, veta", [
    ({}, "Hlas aj povely fungujú."),
    ({"hlas": ("miestny hlas", 70)}, "Miestny hlas nejde od druhej popoludní."),
    ({"povely": ("slovenské povely", 40)}, "Slovenské povely nejdú od pol tretej popoludní."),
    ({"hlas": ("miestny hlas", 40), "prepis": ("miestny prepis reči", 40)},
     "Miestny hlas a miestny prepis reči nejdú od pol tretej popoludní."),
    ({"brana": ("voľný rozhovor", 40), "ai": ("voľný rozhovor", 40)}, "Voľný rozhovor nejde od pol tretej popoludní."),
    ({"hlas": ("miestny hlas", 20 * 60)}, "Miestny hlas nejde od včera."),
    ({"hlas": ("miestny hlas", 40 * 60)}, "Miestny hlas nejde už vyše dňa."),
])
def test_povie_co_nejde_a_odkedy(nejde, veta):
    d = dom()
    hlasenie(d, nejde)
    assert odpoved(d) == veta


def test_dve_poruchy_z_roznych_casov_su_dve_vety():
    d = dom()
    hlasenie(d, {"hlas": ("miestny hlas", 40), "brana": ("voľný rozhovor", 130)})
    assert odpoved(d) == "Voľný rozhovor nejde od jednej popoludní. Miestny hlas nejde od pol tretej popoludní."


def test_co_nevie_to_prizna():
    d = dom()
    assert odpoved(d) == "Neviem, či hlas funguje, dlho ho nikto neskúšal."              # strážca sa ešte neozval
    hlasenie(d)
    d.cakaj(3 * 3600)
    assert odpoved(d).startswith("Neviem") and not d.spusti("redimo_domov_samokontrola_stav")["ok"]
    hlasenie(d)
    assert d.spusti("redimo_domov_samokontrola_stav") == {"ok": True, "veta": "Hlas aj povely fungujú."}
    d.zmen(STRAZ, "off")
    assert odpoved(d) == "Stráženie hlasu je vypnuté."


def test_strazi_od_prveho_dna_a_platena_skuska_caka_na_ano():
    d = dom()
    assert (d.states(STRAZ), d.states(AI)) == ("on", "off")
    assert "neozvem" in d.povedz("RedimoDomovSamokontrolaStrazVypni") and d.states(STRAZ) == "off"
    d.povedz("RedimoDomovSamokontrolaStrazZapni")
    assert "zlomok centa" in d.povedz("RedimoDomovSamokontrolaAiZapni") and (d.states(STRAZ), d.states(AI)) == ("on", "on")
    d.povedz("RedimoDomovSamokontrolaAiVypni")
    assert d.states(AI) == "off"


def test_posledna_sprava_strazcu_plati_aj_ked_pride_ina():
    d = dom()
    hlasenie(d, {"hlas": ("miestny hlas", 40)})
    d._udalost("redimo_domov_samokontrola_zapis", {"ine": 1})
    d._bez()
    assert odpoved(d).startswith("Miestny hlas nejde") and d.teraz - STREDA < timedelta(minutes=1)


# --- náklady na AI ---------------------------------------------------------------------------------------

STROP = "input_number.redimo_domov_samokontrola_strop_ai"


def naklady(d, dnes, mesiac, bez_ceny=0, den=None):
    den = den or d.teraz.strftime("%Y-%m-%d")
    d._udalost("redimo_domov_samokontrola_zapis", {"naklady": {
        "den": den, "dnes": dnes, "mesiac": mesiac, "druhy": [], "bez_ceny": bez_ceny, "modely": [], "strop": 0}})
    d._bez()


@pytest.mark.parametrize("dnes, mesiac, bez_ceny, strop, veta", [
    (0.12, 3.4, 0, "0", "Umelá inteligencia dnes stála asi dvanásť centov a tento mesiac asi tri doláre a štyridsať centov."),
    (0, 0.004, 0, "0", "Umelá inteligencia dnes nestála nič, tento mesiac stála menej ako cent."),
    (0.01, 1, 0, "10", "Umelá inteligencia dnes stála asi jeden cent a tento mesiac asi jeden dolár. Najviac to smie byť desať "
                       "dolárov mesačne."),
    (0.5, 5.02, 0, "5", "Umelá inteligencia dnes stála asi päťdesiat centov a tento mesiac asi päť dolárov a dva centy. Mesačná "
                        "suma sa minula, voľný rozhovor stojí do prvého v mesiaci."),
    (0, 0, 7, "0", "Umelá inteligencia tento mesiac podľa mňa ešte nič nestála. Pri niektorých odpovediach cenu nepoznám, "
                   "skutočná suma je preto vyššia."),
    (0, 2, 7, "5", "Umelá inteligencia dnes nestála nič, tento mesiac stála asi dva doláre. Pri niektorých odpovediach cenu "
                   "nepoznám, rátam pri nich s najvyššou, suma je preto len odhad. Najviac to smie byť päť dolárov mesačne."),
])
def test_povie_kolko_stoji_ai(dnes, mesiac, bez_ceny, strop, veta):
    d = dom(stavy={STROP: strop})
    naklady(d, dnes, mesiac, bez_ceny)
    assert d.povedz("RedimoDomovSamokontrolaNaklady") == veta


def test_stare_naklady_nevydava_za_dnesne():
    d = dom()
    assert d.povedz("RedimoDomovSamokontrolaNaklady") == "Umelá inteligencia tento mesiac podľa mňa ešte nič nestála."
    naklady(d, 0.2, 3, den="2026-01-13")
    assert d.povedz("RedimoDomovSamokontrolaNaklady") == "Umelá inteligencia dnes nestála nič, tento mesiac stála asi tri doláre."
    naklady(d, 0.2, 3, den="2025-12-31")
    assert d.povedz("RedimoDomovSamokontrolaNaklady") == "Umelá inteligencia tento mesiac podľa mňa ešte nič nestála."


def test_strop_sa_da_urcit_aj_zrusit_vetou():
    d = dom()
    assert float(d.states(STROP)) == 0
    assert "najviac päť dolárov" in d.povedz("RedimoDomovSamokontrolaStrop", suma=5) and float(d.states(STROP)) == 5
    assert "nestrážim" in d.povedz("RedimoDomovSamokontrolaStrop", suma=0) and float(d.states(STROP)) == 0


# --- čo dom urobil sám ------------------------------------------------------------------------------------

DNES, PRECO, ID = "RedimoDomovSamokontrolaDnes", "RedimoDomovSamokontrolaPreco", "redimo_domov_"
VECI = {"light.a": {"stav": "off", "oblast": "vzor_obyvacka"}, "light.b": {"stav": "off", "oblast": "vzor_kuchyna"},
        "light.c": {"stav": "off", "oblast": "vzor_kuchyna"}, "climate.a": {"stav": "heat", "oblast": "vzor_obyvacka"},
        "climate.klima": {"stav": "cool", "oblast": "vzor_obyvacka"},
        "media_player.tv": {"stav": "off", "oblast": "vzor_obyvacka", "atributy": {"device_class": "tv"}},
        "media_player.a": {"stav": "idle", "oblast": "vzor_kuchyna"}, "valve.a": "closed",
        "switch.a": {"stav": "off", "oblast": "vzor_kuchyna", "atributy": {"friendly_name": "Čerpadlo"}},
        "cover.a": {"stav": "closed", "oblast": "vzor_detska", "atributy": {"device_class": "shutter"}}}


def riadok(kluc, co, *kde, o=(7, 31), behov=1, den=14, meno="Vlastná"):
    cas = datetime(2026, 1, den, *o, tzinfo=PASMO)
    return {"den": cas.strftime("%Y-%m-%d"), "kluc": kluc, "meno": meno, "co": co, "cas": int(cas.timestamp()), "behov": behov,
            "n": len(kde), "kde": list(kde)}


def dennik(*riadky, od=0, teraz=STREDA, opravene=(), aktualizacia=None, ludia=True):
    """ludia: čo povie integrácia o tom, kto sa pýta. None znamená, že neodpovedala."""
    d = dom(teraz, stavy=VECI)
    if ludia is not None:
        d.odpovede["redimo_domov.dennik_smie"] = lambda dom, entita, data: {"ludia": ludia}
    cas = int(d.teraz.timestamp())
    d._udalost("redimo_domov_samokontrola_zapis", {"dom": {"od": od or cas - 9 * 86400, "riadky": list(riadky)},
                                                   "hlas": {"cas": cas, "nejde": {}, "opravene": list(opravene),
                                                            "aktualizacia": aktualizacia or {}}})
    d._bez()
    return d


@pytest.mark.parametrize("r, veta", [
    (riadok(ID + "svetla_prazdny_dom", "light off", "light.a", "light.b", "light.c"),
     "Okolo pol ôsmej ráno som zhasla tri svetlá v obývačke a v kuchyni, lebo dom ostal prázdny."),
    (riadok(ID + "svetla_prazdny_dom", "light off", "light.a", o=(13, 5), behov=3),
     "Trikrát som zhasla svetlá, lebo dom ostal prázdny, naposledy okolo jednej popoludní."),
    (riadok(ID + "svetla_noc", "light off", "light.b", o=(1, 30)),
     "Okolo pol druhej v noci som zhasla svetlo v kuchyni, lebo už nikto nebol hore."),
    (riadok(ID + "svetla_prazdny_dom", "light on", "light.b", o=(7, 45)),
     "Okolo trištvrte na osem ráno som rozsvietila svetlo v kuchyni, lebo sa niekto práve vrátil."),
    (riadok(ID + "svetla_pohyb_kuchyna", "light off", "light.b", o=(15, 8)),
     "Pred chvíľou som zhasla svetlo v kuchyni, lebo sa tam už nikto nehýbal."),
    (riadok(ID + "kurenie_izby", "climate down", "climate.a", o=(8, 0)),
     "Okolo ôsmej ráno som znížila teplotu v obývačke podľa nastavenia kúrenia."),
    (riadok("vlastna", "climate off", "climate.klima", o=(9, 15), meno="Klíma preč"),
     "Okolo štvrť na desať dopoludnia som vypla klimatizáciu v obývačke podľa automatizácie Klíma preč."),
    (riadok(ID + "tv_prazdna_1", "media_player off", "media_player.tv", o=(10, 0)),
     "Okolo desiatej dopoludnia som vypla televízor v obývačke, lebo v izbe nikto nebol."),
    (riadok("vlastna", "switch on", "switch.a", o=(11, 0), meno="Čerpadlo o jedenástej"),
     "Okolo jedenástej dopoludnia som zapla zariadenie Čerpadlo podľa automatizácie Čerpadlo o jedenástej."),
    (riadok("vlastna", "cover off", "cover.a", o=(6, 45), behov=2, meno="Ráno zatiahni"),
     "Dvakrát som zatiahla rolety podľa automatizácie Ráno zatiahni, naposledy okolo trištvrte na sedem ráno."),
    (riadok(ID + "dohlad_nebezpecenstvo", "valve off", "valve.a", o=(3, 0)),
     "Okolo tretej v noci som zatvorila vodu, lebo niekde tiekla voda."),
], ids=lambda x: x if isinstance(x, str) else "")
def test_povie_co_urobila_sama_a_preco(r, veta):
    assert dennik(r).povedz(DNES) == veta


def test_dovod_ma_len_automatizacia_ktora_v_module_je():
    """Premenovaná automatizácia by stratila dôvod potichu a povedala by len svoje meno."""
    vsetky = {a["id"].removeprefix(ID) for m in p.nacitane() if m != "samokontrola"
              for spolu in (tuple(p.nacitane()), ("hlas", m)) for a in p.vypln(p.bohata(), m, spolu)[0].get("automation", [])}
    text = (p.km.JADRO / "moduly" / "samokontrola" / "balicek.yaml.tpl").read_text(encoding="utf-8")
    dovody = re.findall(r'"(\w+)": (?:"|\[|prazdny)', text[text.index("set DOVODY"):text.index("Spoločné pre obe")])
    assert len(dovody) > 15 and not [d for d in dovody if not d.startswith("poistka_") and not any(
        a == d or a.startswith(d + "_") for a in vsetky)]


def test_vsetko_dnesne_povie_po_poradi_a_rovnaky_dovod_raz():
    d = dennik(riadok(ID + "svetla_pohyb_kuchyna", "light on", "light.b", o=(12, 0), behov=9),
               riadok(ID + "svetla_pohyb_kuchyna", "light off", "light.b", o=(12, 5), behov=9),
               riadok(ID + "svetla_pohyb_obyvacka", "light on", "light.a", o=(14, 0), behov=4),
               riadok(ID + "svetla_noc", "light off", "light.a", o=(23, 30), den=13),              # to bolo včera
               opravene=[{"cas": int(datetime(2026, 1, 14, 4, 0, tzinfo=PASMO).timestamp()), "co": "miestny hlas", "preco": "x"}],
               aktualizacia={"cas": int(datetime(2026, 1, 14, 3, 5, tzinfo=PASMO).timestamp()), "verzia": "2027.2.0"})
    assert d.povedz(DNES) == (
        "Okolo tretej v noci som prešla na novú verziu 2027.2.0. Okolo štvrtej ráno som reštartovala miestny hlas, lebo "
        "nefungoval. Trinásťkrát som rozsvietila svetlá, lebo som zbadala pohyb, naposledy okolo druhej popoludní.")
    d = dennik(*(riadok(f"vlastna_{i}", "light on", "light.a", o=(6 + i, 0), meno=f"Číslo {i}") for i in range(7)))
    veta = d.povedz(DNES)
    assert "Číslo 1" not in veta and "Číslo 2" in veta and veta.endswith("Číslo 6. Ostatné ukáže stránka Domov.")


def test_po_polnoci_je_dnes_este_aj_den_ktory_sa_prave_skoncil():
    vecer = riadok(ID + "svetla_prazdny_dom", "light off", "light.a", o=(20, 0))
    assert "včera okolo ôsmej večer" in dennik(vecer, teraz=datetime(2026, 1, 15, 0, 30, tzinfo=PASMO)).povedz(DNES).lower()
    assert dennik(vecer, teraz=datetime(2026, 1, 15, 7, 0, tzinfo=PASMO)).povedz(DNES) == "Dnes som sama zatiaľ nič neurobila."


def test_co_nevie_o_dnesku_to_prizna():
    assert dom().povedz(DNES) == "Neviem, čo som dnes robila, denník domu sa nespustil."
    od = int(STREDA.timestamp()) - 3600
    assert dennik(od=od).povedz(DNES) == "Dnes som sama zatiaľ nič neurobila. Zapisujem si to od štvrť na tri popoludní."


@pytest.mark.parametrize("co, veta", [
    ("", "Okolo druhej popoludní som rozsvietila svetlo v kuchyni, lebo som zbadala pohyb."),
    ("light off", "Okolo pol ôsmej ráno som zhasla dve svetlá v obývačke a v kuchyni, lebo dom ostal prázdny."),
    ("off", "Okolo desiatej dopoludnia som vypla televízor v obývačke, lebo v izbe nikto nebol."),
    ("climate down", "O ničom takom neviem. Mohol to urobiť niekto vypínačom, hlasom alebo v aplikácii.")])
def test_na_otazku_preco_povie_poslednu_taku_vec(co, veta):
    d = dennik(riadok(ID + "svetla_prazdny_dom", "light off", "light.a", "light.b", behov=2),
               riadok(ID + "tv_prazdna_1", "media_player off", "media_player.tv", o=(10, 0)),
               riadok(ID + "svetla_pohyb_kuchyna", "light on", "light.b", o=(14, 0), behov=9))
    assert d.povedz(PRECO, co=co) == veta


@pytest.mark.parametrize("co", ["[", "(", "*", "light (off|on)", ".*", "\\"])
def test_slovo_z_vety_nie_je_vzor(co):
    """Text od človeka alebo AI sa len porovná. Nezastaví odpoveď ani nevyberie niečo, na čo sa nikto nepýtal."""
    d = dennik(riadok(ID + "svetla_prazdny_dom", "light off", "light.a"))
    assert d.povedz(PRECO, co=co).startswith("O ničom takom neviem.") and not d.chyby


def test_veta_o_zariadeni_najde_kazde_zapnutie_aj_vypnutie():
    """Čo pošlú vety modulu, tomu musí odpoveď rozumieť: „prečo si vypla“ je čokoľvek vypnuté."""
    hodnoty = {x["in"]: x["out"] for x in p.vypln(p.vzor(), "samokontrola", ("hlas", "samokontrola"))[1]["lists"][
        "redimo_domov_samokontrola_cin"]["values"]}
    d = dennik(riadok("a", "switch on", "switch.a", o=(9, 0)), riadok("b", "media_player off", "media_player.tv", o=(10, 0)),
               riadok("c", "climate down", "climate.a", o=(11, 0)))
    assert "som vypla televízor" in d.povedz(PRECO, co=hodnoty["vypla"])
    assert "som zapla zariadenie Čerpadlo" in d.povedz(PRECO, co=hodnoty["zapla zariadenie"])
    assert "som znížila teplotu" in d.povedz(PRECO, co=hodnoty["ubrala teplo"])


# --- komu dom nepovie, kedy a kde kto bol ---------------------------------------------------------------------------

VIAC = " Viac poviem v telefóne tomu, kto to smie vedieť."


@pytest.mark.parametrize("ludia", [False, None])
@pytest.mark.parametrize("r, veta", [
    (riadok(ID + "svetla_prazdny_dom", "light off", "light.a", "light.b"), "Zhasla som svetlá."),
    (riadok(ID + "svetla_prazdny_dom", "light on", "light.b"), "Rozsvietila som svetlá."),
    (riadok(ID + "svetla_pohyb_kuchyna", "light on", "light.b", behov=9), "Rozsvietila som svetlá."),
    (riadok(ID + "svetla_noc", "light off", "light.b"), "Zhasla som svetlá."),
    (riadok(ID + "odchod_navrat", "climate on", "climate.a"), "Zapla som kúrenie."),
    (riadok(ID + "tv_prazdna_1", "media_player off", "media_player.tv"), "Vypla som televízor."),
    (riadok(ID + "budik_svitanie_1", "light on", "light.a"), "Rozsvietila som svetlá."),
    (riadok(ID + "spotrebice_vysavac_sam", "vacuum on", "vacuum.a"), "Pustila som vysávač."),
    (riadok("vlastna", "switch on", "switch.a", meno="Jana prišla"), "Zapla som zariadenia."),
    (riadok(ID + "kurenie_izby", "climate down", "climate.a"), "Znížila som teplotu podľa nastavenia kúrenia."),
    (riadok(ID + "vzduch_odsavanie", "fan off", "fan.a"),
     "Vypla som ventilátor, lebo vlhkosť klesla alebo bežal dosť dlho."),
    (riadok(ID + "dohlad_nebezpecenstvo", "valve off", "valve.a"), "Zatvorila som vodu, lebo niekde tiekla voda."),
], ids=lambda x: x if isinstance(x, str) else "")
def test_kto_nesmie_vediet_o_ludoch_pocuje_len_co_sa_stalo(r, veta, ludia):
    d = dennik(r, ludia=ludia)
    assert (d.povedz(DNES), d.povedz(PRECO, co="")) == (veta + VIAC, veta + VIAC)
    assert d.spusti("redimo_domov_samokontrola_dnes") == {"veta": veta + VIAC}             # to isté dostane AI


def test_co_sa_ludi_netyka_povie_kazdemu():
    d = dennik(riadok(ID + "svetla_prazdny_dom", "light off", "light.a"), riadok(ID + "svetla_noc", "light off", "light.b"),
               aktualizacia={"cas": int(datetime(2026, 1, 14, 3, 5, tzinfo=PASMO).timestamp()), "verzia": "2027.2.0"}, ludia=False)
    assert d.povedz(DNES) == "Okolo tretej v noci som prešla na novú verziu 2027.2.0. Zhasla som svetlá." + VIAC
    assert dennik(ludia=False).povedz(DNES) == "Dnes som sama zatiaľ nič neurobila."


def test_novy_dovod_treba_zaradit():
    """Dôvod, ktorý hovorí o ľuďoch, sa medzi dôvody pre každého nesmie dostať ani omylom."""
    text = (p.km.JADRO / "moduly" / "samokontrola" / "balicek.yaml.tpl").read_text(encoding="utf-8")
    kazdemu = re.findall(r'"(\w+)"', re.search(r"set NIE_O_LUDOCH = \[(.*?)\]", text, re.S)[1])
    dovody = text[text.index("set DOVODY"):text.index("set NIE_O_LUDOCH")]
    for d in kazdemu:
        dovod = re.search(rf'"{d}": (\[.*?\]|"[^"]*")', dovody)[1]
        assert not re.search(r"niekto|nikto|prázdny|pohyb|budík|doma|vrátil|hore", dovod), dovod


# --- čo je v neporiadku: snímače, hlas a nočná kontrola jednou odpoveďou --------------------------------------------

def test_spolocna_odpoved_z_dohladu_hlasu_a_nocnej_kontroly():
    okno = {"binary_sensor.vzor_okno": {"stav": "on", "oblast": "vzor_kuchyna", "atributy": {"device_class": "window"}},
            "binary_sensor.vzor_dvere_vchod": "off", "binary_sensor.vzor_dvere_chodba": "off"}
    d = p.Dom(teraz=STREDA, moduly=("hlas", "dohlad", "samokontrola"), stavy=okno)

    def nocna(*nalezy, pred=12):
        d._udalost("redimo_domov_samokontrola_zapis", {"kontrola": {"cas": int(d.teraz.timestamp()) - pred * 3600, "nalezy": [
            {"co": co, "rada": "Rada."} for co in nalezy]}})
        d._bez()
    hlasenie(d)
    nocna()
    veta = odpoved(d)
    assert veta.startswith("Otvorené okno: v kuchyni.") and veta.endswith("Hlas aj povely fungujú. Nočná kontrola nič nenašla.")
    assert d.povedz("RedimoDomovDohladStav") == veta                               # „je všetko v poriadku?“ je tá istá otázka
    d.zmen("binary_sensor.vzor_okno", "off")
    assert odpoved(d).startswith("V tom, čo strážim, je všetko v poriadku.") and d.spusti("redimo_domov_samokontrola_stav")["ok"]
    hlasenie(d, {"hlas": ("miestny hlas", 40)})
    nocna("Záloha je stará dva dni.", "Na disku je málo miesta.", "Tretia vec.")
    veta = odpoved(d)
    assert veta.endswith("Miestny hlas nejde od pol tretej popoludní. Pri nočnej kontrole som našla tri veci. Záloha je stará "
                         "dva dni. Na disku je málo miesta. Povedzte to agentovi, všetko ukáže stránka Domov.")
    assert not d.spusti("redimo_domov_samokontrola_stav")["ok"]
    nocna(pred=60)
    assert odpoved(d).endswith("Nočná kontrola domu už vyše dvoch dní nebežala.")
    d.spadne = {("script.redimo_domov_dohlad_stav", None)}
    assert odpoved(d) == "Neviem, stav domu sa mi nepodarilo zistiť."              # radšej nič než „všetko je v poriadku“


def test_povie_aj_co_trapi_pocitac_kym_je_to_cerstve():
    d = dom()

    def straz(*nalezy, pred=10):
        d._udalost("redimo_domov_samokontrola_zapis", {"straz": {"cas": int(d.teraz.timestamp()) - pred * 60, "nalezy": [
            {"co": co, "rada": "Rada."} for co in nalezy]}})
        d._bez()
    hlasenie(d)
    assert odpoved(d) == "Hlas aj povely fungujú."                                  # stráž ešte nebežala, nie je čo povedať
    straz("Na disku počítača je voľných už len 3 % (3,0 GB).")
    assert d.spusti("redimo_domov_samokontrola_stav") == {
        "ok": False, "veta": "Na disku počítača je voľných už len 3 % (3,0 GB). Hlas aj povely fungujú."}
    straz("Prvá vec.", "Druhá vec.", "Tretia vec.")
    assert odpoved(d) == "Prvá vec. Druhá vec. Na počítači je toho viac, povedzte to agentovi. Hlas aj povely fungujú."
    straz()
    assert d.spusti("redimo_domov_samokontrola_stav") == {"ok": True, "veta": "Hlas aj povely fungujú."}


def test_ked_sa_straz_pocitaca_dlho_neozve_prizna_ze_nevie():
    """Stojí stroj mozog alebo sa výsledok nedá odovzdať: stará veta stráže už nič nehovorí, ani „v poriadku“."""
    d = dom()
    hlasenie(d)
    d._udalost("redimo_domov_samokontrola_zapis", {"straz": {"cas": int(d.teraz.timestamp()) - 4 * 3600, "nalezy": [
        {"co": "Stará vec.", "rada": "Rada."}]}})
    d._bez()
    assert d.spusti("redimo_domov_samokontrola_stav") == {
        "ok": False, "veta": "Neviem, či je počítač v poriadku, jeho stráž sa vyše troch hodín neozvala."}
