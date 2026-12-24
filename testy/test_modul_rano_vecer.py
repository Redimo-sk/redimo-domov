"""Modul ráno a večer: čo sa povie, čo sa zhasne a čo sa pamätá, vo virtuálnom čase a nad vymyslenými stavmi."""
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from testy import pomoc_moduly as p

PASMO = ZoneInfo("Europe/Bratislava")
MODULY = ("hlas", "budik", "rano_vecer")

KAL, KAL2 = "calendar.vzor_kalendar_rodina", "calendar.vzor_kalendar_rodina_2"
OSOBNY = "calendar.vzor_kalendar_osobne"
POCASIE = "weather.vzor_pocasie_domov"
NOCNE, AKVARIUM = "light.vzor_svetla_nocne", "light.vzor_svetla_nezhasinat"
LAMPA, LAMPA2 = "light.vzor_lampa", "light.vzor_lampa_2"
REPRO, TV = "media_player.vzor_media_vypnut_v_noci", "media_player.vzor_media_vypnut_v_noci_2"
NEVSIMAT = "binary_sensor.vzor_dom_nehlasit"
OKNO, DVERE = "binary_sensor.vzor_okno", "binary_sensor.vzor_zadne_dvere"

RANO = "input_datetime.redimo_domov_rano_vecer_povedane"
POSLANE = "input_datetime.redimo_domov_rano_vecer_poslane"
PRIPOMENUTE = "input_datetime.redimo_domov_rano_vecer_pripomenute"
PRIPOMIENKA = "input_boolean.redimo_domov_rano_vecer_pripomienka"
OSOBNE = "input_boolean.redimo_domov_rano_vecer_osobne"
TICHO, NASE = "input_boolean.redimo_domov_ticho", "input_boolean.redimo_domov_rano_vecer_ticho"
TICHO_DO = "input_datetime.redimo_domov_rano_vecer_ticho_do"
DOVOLENKA = "input_boolean.redimo_domov_dovolenka"


def cas(den=15, hodina=7, minuta=0, mesiac=1, rok=2026):
    return datetime(rok, mesiac, den, hodina, minuta, tzinfo=PASMO)


def okno(stav="on", nazov="Okno v kuchyni", trieda="window"):
    return {"stav": stav, "atributy": {"device_class": trieda, "friendly_name": nazov}}


def udalost(nazov, zaciatok):
    return {"summary": nazov, "start": zaciatok, "end": zaciatok}


def den_predpovede(den, stav="cloudy", hore=5.2, dole=-2.0):
    return {"datetime": f"{den}T12:00:00+01:00", "condition": stav, "temperature": hore, "templow": dole}


class Dom(p.Dom):
    """Pomocník testov nevracia odpoveď služby. Dopĺňa ju pre kalendár, počasie a pre povedz a napis modulu hlas."""

    def __init__(self, teraz=None, stavy=None, *, profil=None, moduly=MODULY, udalosti=None, predpoved=None,
                 pocut=True, **k):
        self.udalosti, self.predpoved, self.pocut = udalosti or {}, predpoved, pocut
        self.povedal, self.napisal, self.dopyty = [], [], []
        super().__init__(profil or p.bohata(), stavy, teraz or cas(), moduly=moduly, **k)

    def _akcia(self, k, premenne):
        sluzba = self.sablona(k["action"], premenne)
        nase = ("calendar.get_events", "weather.get_forecasts", "script.redimo_domov_povedz", "script.redimo_domov_napis")
        if sluzba not in nase:
            yield from super()._akcia(k, premenne)
            return
        data = self.sablona(k.get("data", {}), premenne)
        ciel = self.sablona(k.get("target", {}), premenne).get("entity_id")
        if sluzba == "script.redimo_domov_povedz":
            self.povedal.append((data["text"], data.get("miestnost", "dom")))
            odpoved = {"povedane": self.pocut, "napisane": not self.pocut}
        elif sluzba == "script.redimo_domov_napis":
            self.napisal.append(data["text"])
            odpoved = None
        else:
            self.dopyty.append((sluzba, ciel, data))
            zdroj = self.udalosti.get(ciel, []) if sluzba == "calendar.get_events" else self.predpoved
            if isinstance(zdroj, Exception):
                assert k.get("continue_on_error"), "porucha zdroja nesmie zastaviť zvyšok"
                return
            odpoved = {ciel: {"events" if sluzba == "calendar.get_events" else "forecast": zdroj or []}}
        if "response_variable" in k:
            premenne[k["response_variable"]] = odpoved

    def rano(self):
        return self.povedz("RedimoDomovRanoVecerRano")

    def zopakuj(self):
        return self.povedz("RedimoDomovRanoVecerZopakuj")

    def noc(self):
        return self.povedz("RedimoDomovRanoVecerNoc")

    def budik_zastaveny(self, miestnost="obyvacka", kto="clovek"):
        self._udalost("redimo_domov_budik_zastaveny", {"miestnost": miestnost, "kto": kto})
        self.cakaj(2)

    def posun(self, teraz):
        """Skok v čase bez minút medzi tým."""
        self.teraz = teraz


def plny_den(teraz=None, **k):
    teraz = teraz or cas()
    den = teraz.strftime("%Y-%m-%d")
    k.setdefault("udalosti", {KAL: [udalost("Zubár", f"{den}T09:00:00+01:00")], KAL2: [udalost("Odvoz smetí", den)]})
    k.setdefault("predpoved", [den_predpovede(den)])
    stavy = {POCASIE: "cloudy", KAL: "off", KAL2: "off", OKNO: okno(), **k.pop("stavy", {})}
    return Dom(teraz, stavy, **k)


def vety(text):
    return [v for v in re.split(r"(?<=[.!?]) ", text) if v]


# --- meniny --------------------------------------------------------------------------------------

def test_kalendar_menin_ma_vsetky_dni_aj_priestupny():
    balik, _ = p.vypln(p.bohata(), "rano_vecer")
    text = str(balik["script"]["redimo_domov_rano_vecer_rano"]["sequence"])
    mesiace = next(k["variables"]["meniny_mesiace"] for k in balik["script"]["redimo_domov_rano_vecer_rano"]["sequence"]
                   if "variables" in k and "meniny_mesiace" in k["variables"])
    assert text and [len(m.split("|")) for m in mesiace] == [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    dni = {f"{i:02d}-{j:02d}": d for i, m in enumerate(mesiace, 1) for j, d in enumerate(m.split("|"), 1)}
    assert {k for k, v in dni.items() if not v} == {"01-01", "05-01", "11-02", "12-25"}
    assert (dni["01-02"], dni["02-28"], dni["02-29"], dni["12-24"]) == ("Alexandra,Karina", "Zlatica", "Radomír", "Adam,Eva")


def test_meniny_v_nepriestupnom_aj_priestupnom_roku_a_den_bez_mena():
    def povie(teraz):
        return Dom(teraz, profil=p.chudobna()).rano()
    assert "Radomír" in povie(cas(29, mesiac=2, rok=2028))
    assert "Zlatica" in povie(cas(28, mesiac=2, rok=2027))
    assert "Albín" in povie(cas(1, mesiac=3, rok=2027))
    assert "majú" in povie(cas(2)) and "Alexandra a Karina" in povie(cas(2))
    assert len(vety(povie(cas(1)))) == 1


# --- ráno ----------------------------------------------------------------------------------------

def test_rano_povie_najviac_pat_viet_zo_skutocnych_udajov():
    text = plny_den().rano()
    assert len(vety(text)) == 5 and "ráno" in vety(text)[0]
    for cast in ("Dobroslav", "oblačno, najviac päť stupňov, najmenej mínus dva stupne", "celý deň Odvoz smetí a o deviatej Zubár",
                 "Okno v kuchyni"):
        assert cast in text, text


def test_rano_bez_udajov_vynecha_casti_a_nic_si_nevymysli():
    d = Dom(profil=p.chudobna(), moduly=("hlas", "rano_vecer"))
    text = d.rano()
    assert len(vety(text)) == 2 and "Dobroslav" in text and not d.dopyty


def test_stara_predpoved_a_pokazene_zdroje_sa_vynechaju_a_ostatne_ostane():
    d = plny_den(predpoved=[den_predpovede("2026-01-14")])
    assert "stup" not in d.rano()
    d = plny_den(predpoved=p.ChybaSluzby("počasie"),
                 udalosti={KAL: p.ChybaSluzby("kalendár"), KAL2: [udalost("Plavecký", "2026-01-15T17:00:00+01:00")]},
                 stavy={OKNO: okno("unavailable")})
    text = d.rano()
    assert "o piatej Plavecký" in text and "stup" not in text and "Okno" not in text


def test_nazvy_udalosti_su_len_udaje_skratene_a_najviac_tri():
    den = "2026-01-15"
    d = plny_den(udalosti={KAL: [udalost("Prvá.\n  vec!", f"{den}T08:00:00+01:00"), udalost("", f"{den}T09:00:00+01:00"),
                                 udalost("x" * 200, f"{den}T10:00:00+01:00"), udalost("Štvrtá", f"{den}T11:00:00+01:00"),
                                 udalost("Piata", f"{den}T12:00:00+01:00")]})
    text = d.rano()
    assert "o ôsmej Prvá. vec," in text and "udalosť bez názvu" in text
    assert "x" * 60 in text and "x" * 61 not in text and "a ešte dve ďalšie" in text and "Štvrtá" not in text


def test_prebiehajuca_udalost_a_dopyt_len_na_zvysok_dna():
    d = plny_den(cas(hodina=10), udalosti={KAL: [udalost("Porada", "2026-01-15T09:00:00+01:00")]})
    assert "teraz Porada" in d.rano()
    okna = [(x[2]["start_date_time"], x[2]["end_date_time"]) for x in d.dopyty if x[0] == "calendar.get_events"]
    assert okna == [("2026-01-15 10:00:00", "2026-01-16 00:00:00")] * 2


def test_osobne_kalendare_sa_necitaju_kym_ich_clovek_nezapne():
    udalosti = {OSOBNY: [udalost("Lekár", "2026-01-15T15:00:00+01:00")]}
    d = plny_den(udalosti=udalosti)
    assert "Lekár" not in d.rano() and OSOBNY not in [x[1] for x in d.dopyty]
    d.zmen(OSOBNE, "on")
    assert "o tretej Lekár" in d.zopakuj()


def test_kazde_rano_ine_poradie_a_slova():
    texty = []
    for den in range(12, 17):
        texty.append(plny_den(cas(den)).rano())
    druhe = [vety(t)[1].split()[0] for t in texty]
    assert all(a != b for a, b in zip(druhe, druhe[1:])), druhe
    assert len({vety(t)[0] for t in texty}) >= 3


def test_raz_za_den_zopakuj_znova_a_na_druhy_den_opat():
    d = plny_den()
    cele = d.rano()
    kratke = d.rano()
    assert len(vety(kratke)) == 3 and "zopakuj ráno" in kratke
    assert d.zopakuj() == cele
    d.posun(cas(16))
    assert len(vety(d.rano())) > 3


def test_novy_pomocnik_s_dnesnou_polnocou_a_pozdrav_v_noci_rano_neminu():
    d = plny_den(stavy={RANO: "2026-01-15 00:00:00", POSLANE: "2026-01-15 00:00:00"})
    assert "Dobroslav" in d.rano()
    d = plny_den(cas(hodina=0, minuta=30))
    assert "Dobroslav" in d.rano() and d.states(RANO) == "unknown"


# --- po budíku -----------------------------------------------------------------------------------

def test_udalost_budika_je_ta_ktoru_modul_budik_posiela():
    budik = str(p.vypln(p.bohata(), "budik")[0])
    assert "'event': 'redimo_domov_budik_zastaveny'" in budik


def test_po_budiku_povie_v_izbe_kde_zvonil_a_len_raz_za_den():
    d = plny_den()
    d.budik_zastaveny("obyvacka")
    d.budik_zastaveny("kuchyna")
    assert [m for _, m in d.povedal] == ["obyvacka"] and "Dobroslav" in d.povedal[0][0]
    assert d.states(RANO) == "2026-01-15 07:00:00"
    assert "zopakuj" in d.rano()


def test_po_budiku_bez_hlasu_v_izbe_povie_dom_aj_ked_skoncil_sam():
    d = plny_den()
    d.budik_zastaveny("spalna", "sam")
    assert [m for _, m in d.povedal] == ["dom"]


def test_budik_popoludni_nespusti_rano():
    d = plny_den(cas(hodina=14))
    d.budik_zastaveny()
    assert not d.povedal and d.states(POSLANE) == "unknown"


def test_dobre_rano_hned_po_budiku_nezopakuje_co_dom_prave_hovori():
    d = plny_den()
    d.zmen(POSLANE, "2026-01-15 06:59:30")
    assert d.rano() == "Dobré ráno."
    d.posun(cas(minuta=2))
    assert "Dobroslav" in d.rano()


def test_len_napisany_prehlad_dobre_rano_este_povie_nahlas():
    d = plny_den(cas(hodina=5, minuta=30), pocut=False)
    d.budik_zastaveny()
    assert len(d.povedal) == 1 and d.states(RANO) == "unknown" and d.states(POSLANE) != "unknown"
    assert "Dobroslav" in d.rano()


# --- dobrú noc -----------------------------------------------------------------------------------

def vecer(stavy=None, teraz=None, moduly=MODULY, **k):
    def media_stop(dom, e, data):
        dom._zmen(e, "idle")
    zaklad = {LAMPA: "on", LAMPA2: "off", NOCNE: "on", AKVARIUM: "on",
              REPRO: {"stav": "playing", "atributy": {"device_class": "speaker", "friendly_name": "Reproduktor"}},
              TV: {"stav": "on", "atributy": {"device_class": "tv", "friendly_name": "Televízor"}}}
    k.setdefault("sluzby", {"media_player.media_stop": media_stop})
    return Dom(teraz or cas(hodina=21, minuta=30), {**zaklad, **(stavy or {})}, moduly=moduly, **k)


def test_dobru_noc_zhasne_okrem_nocnych_zastavi_hudbu_a_televizor():
    d = vecer()
    text = d.noc()
    assert [d.states(e) for e in (LAMPA, NOCNE, AKVARIUM, REPRO, TV)] == ["off", "on", "on", "idle", "off"]
    assert text.startswith("Dobrú noc. Zhasla som svetlá. Vypla som, čo ešte hralo."), text
    sluzby = [s for _, s, _ in d.volania]
    assert not [s for s in sluzby if s.split(".")[0] in ("lock", "alarm_control_panel", "cover", "valve")]


def test_dobru_noc_nechspi_reproduktor_co_nehra_a_tmavy_dom():
    d = vecer({LAMPA: "off", REPRO: {"stav": "idle", "atributy": {"device_class": "speaker"}}, TV: "off"})
    text = d.noc()
    assert "Zhasla" not in text and "Vypla" not in text
    assert not d.sluzby_volane("media_player.media_stop", "media_player.turn_off", "homeassistant.turn_off")


def test_pozastavena_hudba_sa_zastavi_a_tvrdohlavy_prehravac_sa_vypne():
    d = vecer({REPRO: "paused"})
    d.noc()
    assert d.sluzby_volane("media_player.media_stop") and d.states(REPRO) == "idle"
    d = vecer(sluzby={})                                        # stop ani pauza nič neurobia
    assert "Vypla som" in d.noc() and d.states(REPRO) == "off"
    assert [s for s, _ in d.sluzby_volane("media_player.media_stop", "media_player.media_pause", "media_player.turn_off")
            ].count("media_player.media_pause") == 1


def test_co_sa_nepodari_sa_povie_a_nedostupne_nezastavi_zvysok():
    d = vecer({LAMPA2: "unavailable"})
    d.pokazene |= {LAMPA, TV}
    text = d.noc()
    assert "Nepodarilo sa mi zhasnúť jedno svetlo." in text and "Jedno svetlo neodpovedá." in text
    assert "Nepodarilo sa mi vypnúť: Televízor." in text and d.states(REPRO) == "idle"


def test_otvorene_a_mlciace_snimace():
    d = vecer({OKNO: okno(), DVERE: okno("unavailable", "Zadné dvere", "door"), NEVSIMAT: okno("on", "Komora", "door"),
               "cover.vzor_garaz": okno("open", "Garáž", "garage"), "cover.vzor_roleta": okno("open", "Roleta", "shutter"),
               "binary_sensor.vzor_pohyb": okno("on", "Pohyb", "motion")})
    text = d.noc()
    assert "Otvorené ostalo: Okno v kuchyni a Garáž, jeden snímač na dverách a oknách neodpovedá." in text, text
    assert "Komora" not in text and "Roleta" not in text and "Pohyb" not in text
    assert "Snímače nehlásia nič otvorené." in vecer({OKNO: okno("off")}).noc()
    assert "Jeden snímač na dverách a oknách neodpovedá." in vecer({OKNO: okno("unavailable")}).noc()
    assert "nímač" not in vecer().noc()


def test_viac_nez_tri_otvorene():
    d = vecer({f"binary_sensor.vzor_okno_{i}": okno("on", f"Okno {i}") for i in range(5)})
    assert "Okno 0, Okno 1, Okno 2 a ešte dve ďalšie." in d.noc()


def test_alarm_sa_len_spomenie():
    panel = "alarm_control_panel.vzor_dom"
    assert "Alarm nie je zapnutý." in vecer({panel: "disarmed"}).noc()
    assert "Alarm" not in vecer({panel: "armed_night"}).noc() and "alarm" not in vecer({panel: "armed_night"}).noc()
    assert "Neviem zistiť, či je alarm zapnutý." in vecer({panel: "unavailable"}).noc()
    assert "alarm" not in vecer().noc().lower()


def budik(cas_zvonenia, opakovanie="raz", izba="obyvacka"):
    return {f"input_select.redimo_domov_budik_opakovanie_{izba}": opakovanie,
            f"input_datetime.redimo_domov_budik_najblizsie_{izba}": cas_zvonenia}


def profil_s_budikmi():
    profil = p.bohata()
    repro = tuple(m.reproduktor for m in profil.miestnosti if m.id in ("obyvacka", "kuchyna"))
    return p.uprav(profil, roly={**profil.roly, "budik.reproduktor": repro})


def test_vecer_povie_najblizsi_budik():
    profil = profil_s_budikmi()

    def povie(stavy, teraz=None):
        d = vecer(profil=profil, teraz=teraz)
        for e, s in stavy.items():
            d._zmen(e, s)
        return d.noc()
    zajtra = budik("2026-01-16 06:30:00")
    assert povie(zajtra).endswith("Budík zazvoní zajtra o pol siedmej ráno.")
    assert povie({**zajtra, **budik("2026-01-16 05:00:00", "každý deň", "kuchyna")}).endswith(
        "Najbližší budík zazvoní zajtra o piatej ráno.")
    assert povie(zajtra, cas(16, 0, 20)).endswith("Budík zazvoní dnes o pol siedmej ráno.")
    assert povie(budik("2026-01-19 06:00:00", "pracovné dni")).endswith("Budík zazvoní v pondelok o šiestej ráno.")
    assert povie(budik("2026-01-16 06:30:00", "vypnutý")).endswith("Budík nie je nastavený.")
    assert povie(budik("unavailable", "unavailable")).endswith("Neviem zistiť, kedy je budík.")
    assert povie({**budik("2026-01-16 06:00:00", "každý deň"), DOVOLENKA: "on"}).endswith("Počas dovolenky budík nezvoní.")


def test_bez_modulu_budik_o_budiku_mlci():
    assert "udík" not in vecer(moduly=("hlas", "rano_vecer")).noc()


# --- nočné ticho ---------------------------------------------------------------------------------

def test_dobra_noc_stisi_do_konca_noci_a_rano_ticho_vypne():
    d = vecer()
    d.noc()
    assert (d.states(TICHO), d.states(NASE), d.states(TICHO_DO)) == ("on", "on", "2026-01-16 06:00:00")
    d.posun(cas(16, 5, 30))
    d.rano()
    assert (d.states(TICHO), d.states(NASE)) == ("off", "off")


def test_ticho_ktore_zapol_clovek_ostane():
    d = vecer({TICHO: "on"})
    d.noc()
    assert d.states(NASE) == "off"
    d.posun(cas(16, 7))
    d.rano()
    assert d.states(TICHO) == "on"


def test_rucne_vypnute_a_znova_zapnute_ticho_uz_domu_nepatri():
    d = vecer()
    d.noc()
    d.zmen(TICHO, "off")
    assert d.states(NASE) == "off"


def test_koniec_noci_aj_po_restarte_a_nie_skor():
    d = Dom(cas(16, 5, 59), {TICHO: "on", NASE: "on", TICHO_DO: "2026-01-16 06:00:00"})
    d.start()
    assert d.states(TICHO) == "on"
    d.cakaj(60)
    assert (d.states(TICHO), d.states(NASE)) == ("off", "off")
    d = Dom(cas(16, 9), {TICHO: "on", NASE: "on", TICHO_DO: "2026-01-16 06:00:00"})
    d.start()
    assert d.states(TICHO) == "off"


def test_koniec_ticha_po_polnoci_cez_zmenu_casu_a_najviac_desat_hodin():
    def do(teraz):
        d = vecer(teraz=teraz)
        d.noc()
        return d.states(TICHO_DO)
    assert do(cas(16, 0, 30)) == "2026-01-16 06:00:00"
    assert do(cas(28, 23, mesiac=3)) == "2026-03-29 06:00:00"
    assert do(cas(24, 23, mesiac=10)) == "2026-10-25 06:00:00"
    assert do(cas(16, 7)) == "2026-01-16 17:00:00"


# --- večerné pripomenutie ------------------------------------------------------------------------

def pred_pripomienkou(teraz=None, stavy=None, **k):
    k.setdefault("udalosti", {KAL: [udalost("Zubár", "2026-01-16T09:00:00+01:00")]})
    k.setdefault("predpoved", [den_predpovede("2026-01-15", hore=20), den_predpovede("2026-01-16", "snowy", 1, -4)])
    k.setdefault("profil", profil_s_budikmi())
    return Dom(teraz or cas(hodina=18, minuta=59), {PRIPOMIENKA: "on", POCASIE: "cloudy", **(stavy or {})}, **k)


def test_pripomienka_je_na_zaciatku_vypnuta():
    d = pred_pripomienkou(stavy={PRIPOMIENKA: "off"})
    d.cakaj(120)
    assert not d.povedal and not d.napisal


def test_pripomienka_povie_zajtrajsok_len_raz():
    d = pred_pripomienkou()
    d._zmen("input_select.redimo_domov_budik_opakovanie_obyvacka", "raz")
    d._zmen("input_datetime.redimo_domov_budik_najblizsie_obyvacka", "2026-01-16 06:30:00")
    d.cakaj(120)
    d.start()
    assert [t for t, _ in d.povedal] == [
        "Pripomienka na zajtra. V kalendári: o deviatej Zubár. Počasie: sneženie, najviac jeden stupeň, "
        "najmenej mínus štyri stupne. Budík zazvoní zajtra o pol siedmej ráno."]
    assert d.dopyty[0][2]["start_date_time"] == "2026-01-16 00:00:00"


def test_pripomienka_dobehne_po_restarte_najviac_dve_hodiny():
    d = pred_pripomienkou(cas(hodina=20, minuta=30), {PRIPOMENUTE: "2026-01-14 19:00:00"})
    d.start()
    d.cakaj(5)
    assert len(d.povedal) == 1
    for teraz, hotove in ((cas(hodina=21, minuta=30), "2026-01-14 19:00:00"), (cas(hodina=19, minuta=30), "2026-01-15 19:00:00")):
        d = pred_pripomienkou(teraz, {PRIPOMENUTE: hotove})
        d.start()
        d.cakaj(5)
        assert not d.povedal


def test_pripomienka_do_prazdneho_domu_pride_do_telefonu():
    profil = profil_s_budikmi()
    prec = {o.pritomnost: "not_home" for o in profil.osoby}
    d = pred_pripomienkou(stavy=prec, profil=profil)
    d.cakaj(120)
    assert not d.povedal and len(d.napisal) == 1


def test_pripomienka_po_polnoci_hovori_o_dnesku():
    d = pred_pripomienkou(cas(16, 0, 29), {"input_datetime.redimo_domov_rano_vecer_pripomienka_cas": "00:30:00"},
                          udalosti={})
    d._zmen("input_datetime.redimo_domov_rano_vecer_pripomienka_cas", "00:30:00")
    d.cakaj(120)
    assert d.povedal[0][0].startswith("Pripomienka na dnes. Počasie: sneženie")


def test_pripomienka_bez_udajov_mlci():
    d = pred_pripomienkou(udalosti={}, predpoved=[], moduly=("hlas", "rano_vecer"))
    d.cakaj(120)
    assert not d.povedal and not d.napisal and d.states(PRIPOMENUTE).startswith("2026-01-15")


def test_ai_dostane_popisane_skripty():
    balik = p.vypln(p.bohata(), "rano_vecer")[0]
    for meno in p.nacitane()["rano_vecer"].pre_ai:
        assert balik["script"][meno.split(".")[1]]["description"]
