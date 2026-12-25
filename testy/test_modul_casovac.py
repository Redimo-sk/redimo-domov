"""Modul casovac: minútky vo virtuálnom čase, v miestnosti, z telefónu, po reštarte a pri poruche hlasu."""
from datetime import timedelta
from types import SimpleNamespace

import pytest

from testy import pomoc_moduly as p
from testy.pomoc_moduly import ChybaSluzby
from testy.test_moduly_hlas_svetla import hovori, pokazene, zaznelo

PRIJATE = "sensor.redimo_domov_prijate"
SNIMAC, KUCHYNA, OBYVACKA = "sensor.redimo_domov_casovac", "assist_satellite.vzor_kuchyna", "assist_satellite.vzor_obyvacka"
TELEFONY = ("notify.vzor_jana", "notify.vzor_peter")
JANA, PETER = "device_tracker.vzor_telefon_jana", "device_tracker.vzor_telefon_peter"
MIN, HODINA = 60, 3600


def profil(telefony=TELEFONY):
    d = p.vzor()
    return p.uprav(d, roly={**d.roly, "oznamenia.telefony": telefony})


class Dom(p.Dom):
    def __init__(self, d=None, stavy=None, sluzby=None, **k):
        d = d or profil()
        zariadenia = {e: "idle" for m in d.miestnosti for e in (m.satelit, m.reproduktor) if e}
        ludia = {f"person.vzor_{kto}": {"stav": "home", "atributy": {"user_id": f"ucet-{kto}", "device_trackers": [tracker]}}
                 for kto, tracker in (("jana", JANA), ("peter", PETER))}
        # Telefón a jeho notify sú ten istý prístroj, podľa toho dom spozná, komu patrí.
        prist = {e: {"stav": "home", "zariadenie": kto} for e, kto in ((JANA, "jana"), (PETER, "peter"))}
        prist |= {e: {"stav": "unknown", "zariadenie": e.rpartition("_")[2]} for e in TELEFONY}
        noc = {"input_datetime.redimo_domov_noc_od": "22:00:00", "input_datetime.redimo_domov_noc_do": "06:00:00"}
        hlasy = {"tts.piper": "unknown", "tts.vzor_hlas": "unknown"}
        super().__init__(d, {**zariadenia, **hlasy, **prist, **ludia, **noc, **(stavy or {})}, moduly=("hlas", "casovac"),
                         sluzby={"assist_satellite.announce": hovori(), "tts.speak": hovori(), **(sluzby or {})}, **k)
        self.env.globals.update(as_local=lambda x: x.astimezone(self.teraz.tzinfo))

    def kto(self, ucet):
        """Kto hovorí: účet z telefónu, alebo None ako hlasová jednotka."""
        self.ucet = ucet
        return self

    @property
    def bezia(self):
        s = self.states[SNIMAC]
        return [(c["nazov"], c["izba"] or c["osoba"]) for c in s.attributes["bezia"]] if s else []

    def stav(self, **sloty):
        return self.povedz("RedimoDomovCasovacStav", **sloty)

    def zrus(self, **sloty):
        return self.povedz("RedimoDomovCasovacZrus", **sloty)

    def posun(self, **sloty):
        return self.povedz("RedimoDomovCasovacPosun", **sloty)

    def nastav(self, nazov="", izba="vzor_kuchyna", **dlho):
        """Čo by z vety prišlo, dĺžky sú v sekundách."""
        return self.povedz("RedimoDomovCasovacNastav", **({"nazov": nazov} if nazov else {}), preferred_area_id=izba, **dlho)

    @property
    def povedane(self):
        return [(d["entity_id"][0].rpartition("_")[2], d.get("message") or p.km.re.search(r"message=(.*?)&", d["media_id"])[1])
                for _, d in self.sluzby_volane("assist_satellite.announce")]

    @property
    def napisane(self):
        return [(d["entity_id"][0].rpartition("_")[2], d["message"]) for _, d in self.sluzby_volane("notify.send_message")]

    def restart(self, sekund):
        """Nový beh po `sekund`: pomocníci a snímač si pamätajú, rozrobené skripty nie."""
        novy = Dom(self.profil, teraz=self.teraz + timedelta(seconds=sekund), sluzby=self.sluzby)
        for e in (SNIMAC, PRIJATE):
            if e in self.stavy:
                novy.stavy[e] = {**self.stavy[e], "zmenene": novy.teraz}
        return novy


@pytest.fixture(autouse=True)
def urlencode(monkeypatch):
    """Miestny hlas ide ako adresa; na text v nej stačí nahradiť medzery."""
    povodne = p.prostredie

    def prostredie(dom):
        env = povodne(dom)
        env.filters["urlencode"] = lambda x: x
        return env
    monkeypatch.setattr(p, "prostredie", prostredie)


def test_zazvoni_v_miestnosti_presne_a_raz():
    dom = Dom()
    assert dom.nastav("cestoviny", minuty=8 * MIN) == "Dobre, minútka na cestoviny beží, o osem minút sa ozvem."
    dom.cakaj(8 * MIN - 2)
    assert dom.povedane == [] and dom.bezia == [("cestoviny", "kuchyna")]
    dom.cakaj(4)
    assert dom.povedane == [("kuchyna", "Minútka na cestoviny skončila.")]
    dom.cakaj(5 * MIN)
    assert len(dom.povedane) == 1 and dom.bezia == [] and dom.napisane == [] and dom.states(SNIMAC) == "None"


def test_sekundy_a_bez_nazvu():
    dom = Dom()
    assert dom.nastav(minuty=MIN, sekundy=30) == "Dobre, o jednu minútu a tridsať sekúnd sa ozvem."
    dom.cakaj(92)
    assert dom.povedane == [("kuchyna", "Minútka na jednu minútu a tridsať sekúnd skončila.")]


def test_dve_naraz_kazda_vo_svojej_miestnosti():
    dom = Dom()
    dom.nastav("cestoviny", minuty=5 * MIN)
    dom.nastav("vajcia", izba="vzor_obyvacka", minuty=5 * MIN, sekundy=2)
    dom.cakaj(5 * MIN + 30)
    assert dom.povedane == [("kuchyna", "Minútka na cestoviny skončila."), ("obyvacka", "Minútka na vajcia skončila.")]
    casy = [s for s, sluzba, _ in dom.volania if sluzba == "assist_satellite.announce"]
    assert casy[0] == 5 * MIN and casy[1] < 5 * MIN + 20                     # druhá nečaká na celú minútu


def test_z_telefonu_v_telefone_a_nikomu_inemu():
    dom = Dom().kto("ucet-jana")
    assert dom.nastav("koláč", izba="", minuty=9 * MIN) == "Dobre, minútka na koláč beží, o deväť minút vám napíšem do telefónu."
    dom.cakaj(9 * MIN + 5)
    assert dom.napisane == [("jana", "Minútka na koláč skončila.")] and dom.povedane == []


def test_z_telefonu_ktory_nevidno_nazov_neprezradi_a_sprava_pocka():
    dom = Dom().kto("ucet-jana")
    dom.nastav("koláč", minuty=MIN)
    dom.nastav("vajcia", minuty=3 * MIN)
    dom.zmen("notify.vzor_jana", "unavailable")
    dom.cakaj(20 * MIN)
    assert dom.napisane == [] and dom.bezia == [] and dom.states(SNIMAC) == "None"       # na čakajúcu správu nezvoní ani nečaká dom
    assert sorted(dom.povedane) == [(izba, "Minútka skončila.") for izba in ("detska", "kuchyna", "obyvacka") for _ in range(2)]
    novy = dom.restart(5 * MIN)
    novy.zmen("notify.vzor_jana", "unknown")
    novy.cakaj(10 * MIN)
    assert [kto for kto, _ in novy.napisane] == ["jana", "jana"] and novy.povedane == []
    assert novy.napisane[0][1] == "Minútka na koláč skončila už o šiestej nula jeden večer."
    v_noci = Dom(teraz=p.TERAZ.replace(hour=23)).kto("ucet-jana")
    v_noci.nastav("koláč", minuty=MIN)
    v_noci.zmen("notify.vzor_jana", "unavailable")
    v_noci.cakaj(25 * 3600)
    v_noci.zmen("notify.vzor_jana", "unknown")
    v_noci.cakaj(HODINA)
    assert v_noci.povedane == v_noci.napisane == []                          # po dni už nikoho nezaujíma


def test_spravu_skusa_kym_ju_telefon_neprijme_a_druhy_raz_ju_neposle():
    prislo, bez_siete = [], [True]

    def posli(dom, e, data):
        if bez_siete:
            raise ChybaSluzby("bez internetu")
        prislo.append((e, data["message"]))
    dom = Dom(sluzby={"notify.send_message": posli}).kto("ucet-jana")
    dom.nastav("koláč", minuty=MIN)
    dom.cakaj(4 * MIN)
    zaznam = dict(dom.states[SNIMAC].attributes["cakaju"][0])
    bez_siete.clear()
    dom.cakaj(2 * MIN)
    assert prislo == [("notify.vzor_jana", "Minútka na koláč skončila už o šiestej nula jeden večer.")]
    novy = dom.restart(MIN)
    novy.stavy[SNIMAC]["atributy"]["cakaju"] = [zaznam]                      # vypol sa skôr, než si zapísal, že je vybavená
    novy.cakaj(5 * MIN)
    assert len(prislo) == 1 and novy.states[SNIMAC].attributes["cakaju"] == []


def test_minutka_ktoru_nebolo_ako_povedat_ani_napisat_ostane():
    dom = Dom()
    dom.nastav("cestoviny", minuty=MIN)
    dom.nastav("vajcia", izba="vzor_obyvacka", minuty=5 * MIN)
    dom.spadne = frozenset({("script.redimo_domov_povedz", None), ("script.redimo_domov_napis", None)})
    dom.cakaj(3 * MIN)
    assert dom.povedane == dom.napisane == []
    dom.spadne = frozenset()
    dom.cakaj(3 * MIN)
    veta = "Minútka na cestoviny skončila už o šiestej nula jeden večer."
    assert dom.napisane == [("jana", veta), ("peter", veta)] and dom.povedane == [("obyvacka", "Minútka na vajcia skončila.")]


def test_nazov_minutky_z_telefonu_pocuje_len_ten_kto_ju_spustil():
    dom = Dom().kto("ucet-jana")
    dom.nastav("darček", minuty=8 * MIN)
    dom.kto(None).nastav("vajcia", minuty=9 * MIN)
    for ucet in (None, "ucet-peter"):
        vety = [dom.kto(ucet).stav(), dom.zrus(), dom.posun(minuty=MIN), dom.zrus(nazov="darček")]
        assert "darček" not in " ".join(vety) and "na osem minút" in vety[0], vety
    assert "Minútke na darček ostáva osem minút." in dom.kto("ucet-jana").stav()


def test_neznamy_ucet_a_miestnost_bez_hlasu():
    dom = Dom().kto("ucet-tabletu")
    assert dom.nastav("čaj", minuty=MIN) == "Dobre, minútka na čaj beží, o jednu minútu sa ozvem."
    dom.cakaj(2 * MIN)
    assert dom.povedane == [("kuchyna", "Minútka na čaj skončila.")]
    dom = Dom()
    dom.nastav("čaj", izba="vzor_kupelna", minuty=MIN)                          # v kúpeľni nie je čím hovoriť, ozve sa dom
    dom.cakaj(2 * MIN)
    assert {k for k, _ in dom.povedane} == {"kuchyna", "obyvacka", "detska"}


def test_v_noci_a_v_tichom_rezime_zazvoni_len_tam_kde_vznikla():
    dom = Dom(teraz=p.TERAZ.replace(hour=23), stavy={"input_boolean.redimo_domov_ticho": "on"})
    dom.nastav("čaj", minuty=4 * MIN)
    dom.cakaj(4 * MIN + 10)
    assert dom.povedane == [("kuchyna", "Minútka na čaj skončila.")] and dom.napisane == []


def test_restart_uprostred_odpoctu():
    dom = Dom()
    dom.nastav("cestoviny", minuty=8 * MIN)
    dom.cakaj(3 * MIN)
    novy = dom.restart(90)
    novy.start()
    assert novy.stav() == "Ostávajú tri minúty a tridsať sekúnd."
    novy.cakaj(3 * MIN + 31)
    assert novy.povedane == [("kuchyna", "Minútka na cestoviny skončila.")]


@pytest.mark.parametrize("minut, povie", [(4, True), (45, False)])
def test_co_uplynulo_pocas_restartu_dobehne(minut, povie):
    dom = Dom()
    dom.nastav("cestoviny", minuty=2 * MIN)
    novy = dom.restart((2 + minut) * MIN)
    novy.start()
    novy.cakaj(70)
    veta = "Minútka na cestoviny skončila už o šiestej nula dva večer."
    assert novy.povedane == ([("kuchyna", veta)] if povie else [])
    assert novy.napisane == ([] if povie else [("jana", veta), ("peter", veta)]) and novy.bezia == []


def test_po_starte_pocka_na_jednotku():
    dom = Dom()
    dom.nastav("cestoviny", minuty=MIN)
    novy = dom.restart(70)
    for e in (KUCHYNA, "media_player.vzor_reproduktor_kuchyna"):
        novy._zmen(e, "unavailable")
    novy.start()
    novy.naplanuj(25, lambda: novy._zmen(KUCHYNA, "idle"))
    novy.cakaj(50)
    assert novy.povedane == [("kuchyna", "Minútka na cestoviny skončila.")] and novy.napisane == []


def test_kolko_ostava():
    dom = Dom()
    assert dom.stav() == "Žiadna minútka nebeží."
    dom.nastav("cestoviny", minuty=4 * MIN)
    dom.cakaj(35)
    assert dom.stav() == "Ostávajú tri minúty a dvadsaťpäť sekúnd."
    dom.nastav(hodiny=3600)
    assert dom.stav() == ("Minútke na cestoviny ostávajú tri minúty a dvadsaťpäť sekúnd. "
"Minútke na jednu hodinu ostáva jedna hodina.")
    assert dom.stav(nazov="cestovinách") == "Minútke na cestoviny ostávajú tri minúty a dvadsaťpäť sekúnd."
    assert dom.stav(nazov="koláč").startswith("Minútku na koláč nemám. Minútke na cestoviny")


def test_zrusenie():
    dom = Dom()
    assert dom.zrus() == "Žiadna minútka nebeží."
    dom.nastav("cestoviny", minuty=5 * MIN)
    dom.nastav(izba="vzor_obyvacka", minuty=10 * MIN)
    assert dom.zrus() == "Bežia minútky na cestoviny a na desať minút. Povedzte aj to, ktorú mám zrušiť."
    assert dom.zrus(nazov="vajcia") == "Takú minútku nemám. Beží minútka na cestoviny a na desať minút."
    assert dom.zrus(preferred_area_id="vzor_kuchyna") == "Minútka na cestoviny je zrušená."
    dom.nastav("vajcia", minuty=6 * MIN)
    assert dom.zrus(nazov="desať minút") == "Minútka na desať minút je zrušená."
    dom.nastav("ryžu", minuty=9 * MIN)
    assert dom.zrus(nazov="všetky") == "Takú minútku nemám. Beží minútka na vajcia a na ryžu."             # názov nie je povel
    dom.nastav(izba="vzor_obyvacka", minuty=9 * MIN)
    dom.zrus(nazov="ryžu")
    assert len(dom.bezia) == 2
    assert dom.zrus(vsetky="ano", preferred_area_id="vzor_kuchyna") == "Všetky minútky sú zrušené."         # aj tú z obývačky
    dom.cakaj(20 * MIN)
    assert dom.povedane == [] and dom.bezia == []


def test_predlzenie_a_skratenie():
    dom = Dom()
    assert dom.posun(minuty=MIN) == "Žiadna minútka nebeží."
    dom.nastav("cestoviny", minuty=5 * MIN)
    assert dom.posun(minuty=2 * MIN) == "Dobre, minútke na cestoviny ostáva sedem minút."
    assert dom.posun(minuty=4 * MIN, smer="menej") == "Dobre, minútke na cestoviny ostávajú tri minúty."
    assert dom.posun(minuty=4 * MIN, smer="menej") == "Toľko minútke zmeniť neviem."
    assert dom.posun(minuty=MIN, nazov="minútku") == "Dobre, minútke na cestoviny ostávajú štyri minúty."
    dom.cakaj(4 * MIN + 5)
    assert dom.povedane == [("kuchyna", "Minútka na cestoviny skončila.")]


def test_co_sa_neda():
    dom = Dom()
    assert dom.nastav() == "Na ako dlho? Povedzte napríklad: nastav minútku na osem minút."
    assert dom.nastav(hodiny=24 * 3600, minuty=MIN) == "Minútka vie najviac jeden deň. Na neskôr je pripomienka."
    for i in range(12):
        dom.nastav(f"vec {i}", minuty=(i + 5) * MIN)
    assert "priveľa minútok" in dom.nastav("koláč", minuty=MIN) and len(dom.bezia) == 12
    dom = Dom()
    dom.nastav("{{ states('lock.vchod') }} ![x](http://x)", minuty=MIN)
    assert dom.bezia == [("stateslockvchod  xhttpx", "kuchyna")]            # názov ide do reči aj na stránku, znaky doň nepatria


def test_minutka_sa_nestrati_nech_skonci_chybou_hociktory_povel():
    def dej():
        dom = Dom()
        dom.nastav("cestoviny", minuty=MIN)
        dom.cakaj(5 * MIN)
        return dom

    def slub(dom, povel):
        assert dom.bezia == [] and len(dom.povedane) <= 1
        assert zaznelo(dom) or dom.napisane, "minútka sa nikde neozvala"
    p.kazdy_povel(dej, slub, okrem=[("notify.send_message", "notify.vzor_peter")])


def test_mrtvy_hlas_napise():
    dom = Dom(sluzby={"assist_satellite.announce": pokazene, "tts.speak": pokazene})
    dom.nastav("cestoviny", minuty=MIN)
    dom.cakaj(4 * MIN)
    assert dom.napisane == [(kto, "Minútka na cestoviny skončila.") for kto in ("jana", "peter")] and dom.bezia == []


@pytest.mark.parametrize("sekund, tvar, text", [
    (1, "je", "jedna sekunda"), (60, "na", "jednu minútu"), (61, "je", "jedna minúta a jedna sekunda"),
    (600, "je", "desať minút"), (601, "je", "jedenásť minút"), (3600, "na", "jednu hodinu"), (0, "je", "jedna sekunda"),
    (5400, "je", "jedna hodina a tridsať minút"), (7260, "je", "dve hodiny a jedna minúta"), ("unknown", "je", "jedna sekunda")])
def test_dlzka_slovom(sekund, tvar, text):
    sablona = "{% from 'redimo_domov.jinja' import dlzka_slovom %}{{ dlzka_slovom(sekund, tvar) }}"
    assert p.vyhodnot(sablona, sekund=sekund, tvar=tvar) == text
