"""Modul hudba vo virtuálnom čase: púšťanie a pravda o ňom, stíšenie, hlásenia, budík, noc, reštart a zoznam staníc."""
from datetime import datetime, timezone
from types import MappingProxyType, SimpleNamespace as Ns
from zoneinfo import ZoneInfo

import pytest

from testy import pomoc_moduly as p
from testy.pomoc_moduly import ChybaSluzby, km

OBYVACKA, KUCHYNA, DETSKA = (f"media_player.vzor_reproduktor_{x}" for x in ("obyvacka", "kuchyna", "detska"))
JEDNOTKA = "assist_satellite.vzor_kuchyna"
STAV, TICHO = "sensor.redimo_domov_hudba_stav", "input_boolean.redimo_domov_ticho"
POVEDZ, ZVONI = "script.redimo_domov_povedz", "input_boolean.redimo_domov_budik_zvoni_kuchyna"
# Vymyslené adresy, aby testy nezáviseli od toho, ktoré stanice práve vysielajú. Skutočný zoznam sa skúša na konci.
STANICE = {i: {"meno": m, "co": co, "adresy": [f"https://{i}.example/a.mp3", f"http://{i}.example/a.mp3"]} for i, m, co in (
    ("slovensko", "Rádio Slovensko", "Rádio Slovensko"), ("expres", "Rádio Expres", "Rádio Expres"),
    ("europa2", "Európa 2", "stanicu Európa 2"), ("fun", "Fun rádio", "Fun rádio"), ("vlna", "Rádio Vlna", "Rádio Vlna"))}
EXPRES = STANICE["expres"]["adresy"]
VECER = datetime(2026, 1, 14, 23, 0, tzinfo=timezone.utc)
VIE = {"pause": 1, "volume_set": 4, "turn_off": 256, "play_media": 512, "stop": 4096, "browse": 131072, "announce": 1048576}
VSETKO = sum(v for k, v in VIE.items() if k != "announce")
PESNICKY = tuple(f"Pieseň {n}.mp3" for n in range(1, 8))


class Stavy(p.Stavy):
    """Stavy aj s tým, kto ich zmenil. Spoločný pomocník to nepotrebuje."""

    def _stav(self, entity_id):
        s = super()._stav(entity_id)
        if s:
            s.context = self._dom.kto.get(entity_id) or Ns(id="c." + entity_id, user_id=None)
        return s

    def __getattr__(self, meno):
        x = super().__getattr__(meno)
        return Stavy(self._dom, meno) if isinstance(x, p.Stavy) else x


class Dom(p.Dom):
    """Dom s reproduktormi, ktoré sa správajú ako skutočné: vypnutý nehlási hlasitosť, mŕtva adresa nehrá, reč preruší hudbu.

    mrtve: adresy, ktoré nejdú; klamu: adresy, pri ktorých prehrávač tvrdí, že hrá, kým sa ho dom neopýta.
    dlzka: pesničky v sekundách, None = prehrávač dĺžku nehlási; krok: najmenší krok hlasitosti; bez_obsahu: nehlási, čo hrá;
    hluche: reproduktory, ktoré povel prijmú, ale nič neurobia. stanice=None nechá zoznam z modulu.
    """

    def __init__(self, stavy=None, teraz=p.TERAZ, *, profil=None, moduly=("hlas", "hudba"), jednotky=True, vie=VSETKO,
                 stav="idle", stanice=STANICE):
        self.kto, self.beh, self.skutocna, self.mrtve, self.klamu = {}, {}, {}, set(), set()
        self.dlzka, self.krok, self.bez_obsahu, self.pesnicky, self.hluche = 180, 0.01, False, PESNICKY, set()
        profil = profil or p.vzor()
        zaklad = {"input_datetime.redimo_domov_noc_od": "22:00:00", "input_datetime.redimo_domov_noc_do": "06:00:00",
                  "tts.vzor_hlas": "unknown", "tts.piper": "unknown",
                  # Asistentka sa už predstavila, inak by po prvom rozhovore hovorila ešte raz.
                  "input_text.redimo_domov_predstavenie_osoby": " ".join(o.id for o in (profil or p.vzor()).osoby),
                  "input_text.redimo_domov_predstavenie_izby": "obyvacka kuchyna detska"}
        for m in profil.miestnosti:
            if m.reproduktor:
                self.skutocna[m.reproduktor] = 0.5
                zaklad[m.reproduktor] = {"stav": stav, "oblast": m.oblast_ha, "zariadenie": "z_" + m.id,
                                         "atributy": {"volume_level": None if stav == "off" else 0.5, "supported_features": vie}}
            if m.satelit and jednotky:
                zaklad[m.satelit] = {"stav": "idle", "oblast": m.oblast_ha, "zariadenie": "j_" + m.id}
        super().__init__(profil, {**zaklad, **(stavy or {})}, teraz, moduly=moduly, sluzby={
            "media_player.play_media": self._hraj, "media_player.media_stop": self._stop, "media_player.media_pause": self._stop,
            "media_player.turn_off": self._stop, "media_player.volume_set": self._hlasitost, "tts.speak": self._rec,
            "homeassistant.update_entity": self._opytaj, "assist_satellite.announce": self._jednotka})
        self.states = Stavy(self)
        self.env.globals["states"] = self.env.filters["states"] = self.states
        for x in (*self.skripty.values(), *self.automatizacie):
            if stanice and "STANICE" in x.get("variables", {}):
                x["variables"]["STANICE"] = stanice

    # --- čo spoločný pomocník nevie: spúšťač na atribút, čo bolo predtým, a priečinok s hudbou
    def _zmen(self, entita, stav, atributy=None):
        if entita == STAV:
            self.stavy.setdefault(entita, self._stav("unknown"))
        self._pred = self.states[entita]
        super()._zmen(entita, stav, atributy)
        for a in self.automatizacie:
            for t in a["triggers"]:
                if "attribute" in t and entita in t["entity_id"] and self._pred and (
                        self._pred.attributes.get(t["attribute"]) != self.stavy[entita]["atributy"].get(t["attribute"])):
                    self._spust_automatizaciu(a, t, {"entity_id": entita, "from_state": self._pred,
                                                     "to_state": self.states[entita]})

    def _spust_automatizaciu(self, a, t, polia):
        if "from_state" in polia and "for" not in t:
            polia = {**polia, "from_state": self._pred}
        super()._spust_automatizaciu(a, t, polia)

    def _stav_spustac(self, a, t, *zmena):
        if "attribute" not in t:
            super()._stav_spustac(a, t, *zmena)

    def _akcia(self, k, premenne):
        if k["action"] != "media_player.browse_media":
            yield from super()._akcia(k, premenne)
            return
        citac = self.sablona(k["target"]["entity_id"], premenne)
        assert self.vie(citac) & VIE["browse"] and self.states(citac) != "unavailable" and k["data"]["media_content_type"] == ""
        if self.pesnicky is None:
            self.chyby.append("priečinok nie je")
            return
        deti = [Ns(title=x, media_content_type=t, media_content_id=f"{k['data']['media_content_id']}/{x}")
                for x, t in [*((x, "audio/mpeg") for x in self.pesnicky), ("obal.jpg", "image/jpeg"), ("Album", "")]]
        premenne[k["response_variable"]] = {citac: Ns(children=deti)}

    # --- prehrávače
    def vie(self, e):
        return self.stavy[e]["atributy"].get("supported_features", 0)

    def _treba(self, e, povel):
        if not self.vie(e) & VIE[povel]:
            raise ChybaSluzby(f"{e} nepozná {povel}")

    def _prehravac(self, e, stav, kto=None, **a):
        """Zmena, ktorú ohlási sám prehrávač. Vypnutý nehlási nič okrem toho, čo vie."""
        self.kto[e] = Ns(id=kto or f"sam{len(self.volania)}.{self.teraz}", user_id="u1" if kto == "aplikacia" else None)
        nic = dict.fromkeys(("media_content_id", "media_title", "media_duration", "media_position", "media_position_updated_at"))
        stare = {} if stav in ("idle", "off") else self.stavy[e]["atributy"]
        self._zmen(e, stav, {**nic, **stare, "volume_level": None if stav == "off" else self.skutocna[e], **a})

    def _o(self, e, za, co):
        beh = self.beh[e]
        self.naplanuj(za, lambda: self.beh[e] == beh and self.states(e) != "unavailable" and co())

    def _hraj(self, _, e, data):
        self._treba(e, "play_media")
        self.beh[e], co = self.beh.get(e, 0) + 1, data["media_content_id"]
        if co in self.mrtve:
            return self._o(e, 1, lambda: self._prehravac(e, "idle"))
        moje = co.startswith("media-source")
        a = {} if self.bez_obsahu else {"media_content_id": co.replace("media-source://media_source/local", "http://ha")}
        if moje and self.dlzka:
            a |= {"media_duration": self.dlzka, "media_position": 0}

        def zacni():
            self._prehravac(e, "playing", media_position_updated_at=self.teraz, **a)
            if moje:
                self._o(e, self.dlzka or 180, lambda: self._prehravac(e, "idle"))
        self._o(e, 1, zacni)

    def _opytaj(self, _, e, data):
        if self.stavy[e]["atributy"].get("media_content_id") in self.klamu:
            self._prehravac(e, "off")

    def _stop(self, _, e, data):
        povel = self.volania[-1][1].split(".")[1].replace("media_", "")
        self._treba(e, povel)
        if e not in self.hluche:
            self.beh[e] = self.beh.get(e, 0) + 1
            self._prehravac(e, {"stop": "idle", "pause": "paused", "turn_off": "off"}[povel], kto="skript")

    def _hlasitost(self, _, e, data):
        self._treba(e, "volume_set")
        if e not in self.hluche:
            self._nastav(e, round(data["volume_level"] / self.krok) * self.krok)

    def _nastav(self, e, hlasitost):
        self.skutocna[e] = round(hlasitost, 4)
        if self.states(e) not in ("off", "unavailable"):
            self._zmen(e, self.states(e), {"volume_level": self.skutocna[e]})

    def _rec(self, _, e, data):
        """Hlas na reproduktore: kto ho nevie vložiť do hudby, tomu hudbu preruší."""
        e = data["media_player_entity_id"]
        if self.vie(e) & VIE["announce"]:
            return
        self.beh[e] = self.beh.get(e, 0) + 1
        self._prehravac(e, "playing", **({} if self.bez_obsahu else {"media_content_id": "http://ha/api/tts_proxy/x.mp3"}))
        self._o(e, 4, lambda: self._prehravac(e, "idle"))

    def _jednotka(self, _, e, data):
        self._zmen(e, "responding")
        self.naplanuj(4, lambda: self._zmen(e, "idle"))

    # --- čo robí test
    def nastav(self, e, hlasitost):
        """Človek zmenil hlasitosť na prehrávači; vypnutý o tom nepovie."""
        self._nastav(e, hlasitost)
        self._bez()

    def prerus(self, e, stav="idle", kto=None):
        """Prehrávač zastavil niekto mimo modulu: tlačidlom, v aplikácii alebo iným skriptom."""
        self.beh[e] = self.beh.get(e, 0) + 1
        self._prehravac(e, stav, kto=kto)
        self._bez()

    def povel(self, zamer, odkial="vzor_kuchyna", **sloty):
        return self.povedz("RedimoDomovHudba" + zamer, preferred_area_id=odkial, **sloty)

    def zaznam(self, e=KUCHYNA):
        return (self.stavy.get(STAV) or {"atributy": {}})["atributy"].get("prehravace", {}).get(e)

    def pustene(self, e=KUCHYNA, od=0):
        return [d["media_content_id"] for _, s, d in self.volania[od:] if s == "media_player.play_media" and e in d["entity_id"]]

    def hlasitosti(self, e=KUCHYNA):
        return [d["volume_level"] for _, s, d in self.volania if s == "media_player.volume_set" and e in d["entity_id"]]

    def povedane(self):
        return [d.get("message", "") for _, s, d in self.volania if s in ("tts.speak", "assist_satellite.announce")]

    def napisane(self):
        return [d["message"] for _, s, d in self.volania if s == "persistent_notification.create"]

    def restart(self):
        """Home Assistant naštartoval: rozbehnuté skripty zanikli, časy zmien sú čerstvé, záznam ostal."""
        self._behy, self._drzi = [], {}
        for e, s in self.stavy.items():
            s["zmenene"], s["stav"] = self.teraz, "off" if e.startswith("script.") else s["stav"]
        self.start()


def s_udajmi(*stanice, **polia):
    """Vzorová domácnosť so stanicami v moduly/hudba.json."""
    return p.uprav(p.vzor(), udaje_modulov=MappingProxyType({"hudba": {"stanice": stanice}}), **polia)


def hra(d, **sloty):
    """Hudba, ktorá už hrá v kuchyni."""
    odpoved = d.povel("Pusti", **({"co": "radio", "stanica": "expres"} | sloty))
    d.cakaj(12)
    assert d.states(KUCHYNA) == "playing" and d.zaznam()["stav"] == "hra", (odpoved, d.zaznam(), d.chyby)
    return d


# --- púšťanie a pravda o ňom -------------------------------------------------------------------

def test_radio_hra_tam_kde_povel_zaznel_a_hlasitost_nezmeni():
    d = Dom()
    assert d.povel("Pusti", co="radio", stanica="expres") == "Púšťam Rádio Expres v kuchyni."
    d.cakaj(600)
    assert d.pustene() == EXPRES[:1] and d.states(KUCHYNA) == "playing" and not d.pustene(OBYVACKA)
    assert not d.hlasitosti() and not d.povedane() and not d.chyby
    assert d.povel("CoHra") == "V kuchyni hrá Rádio Expres."


def test_bez_miestnosti_sa_opyta_a_nic_nepusti():
    d = Dom()
    assert d.povel("Pusti", "", co="radio") == "V ktorej miestnosti to má hrať?"
    assert d.povel("Pusti", "vzor_kupelna", co="radio") == "V ktorej miestnosti to má hrať?"
    assert d.povel("Pusti", co="radio", izba="kupelna") == "V kúpeľni nemám reproduktor."
    for udaje, odpoved in (({"stanica": "Vymyslená", "miestnost": "Kuchyňa"}, "Takú stanicu nepoznám."),
                           ({"miestnost": "garáž"}, "Takú miestnosť nepoznám.")):   # takto to pošle AI
        assert d.spusti("redimo_domov_hudba_pusti", co="radio", **udaje)["odpoved"] == odpoved
    d.zmen(KUCHYNA, "unavailable")
    assert d.povel("Pusti", co="radio") == "Reproduktor v kuchyni neodpovedá."
    d.cakaj(60)
    assert not d.pustene() and not d.zaznam()


def test_spolocny_reproduktor_dvoch_miestnosti_a_jediny_v_dome():
    def dom(*izby):
        return Dom(profil=p.uprav(p.vzor(), miestnosti=tuple(
            p.uprav(m, reproduktor=KUCHYNA if m.id in izby else None) for m in p.vzor().miestnosti)))
    d = hra(dom("kuchyna", "obyvacka"))
    assert d.povel("CoHra", "vzor_obyvacka") == "V obývačke hrá Rádio Expres."
    assert d.povel("Zastav", "vzor_obyvacka") == "Hudba v obývačke je vypnutá." and d.states(KUCHYNA) == "idle"
    assert dom("kuchyna").povel("Pusti", "", co="radio") == "Púšťam Rádio Slovensko v kuchyni."


def test_vsade_hra_aj_ked_jeden_mlci_a_druhy_povel_nepozna():
    d = Dom()
    d.zmen(OBYVACKA, "unavailable")
    d.stavy[DETSKA]["atributy"]["supported_features"] = VSETKO - VIE["play_media"]
    assert d.povel("Pusti", co="radio", stanica="fun", izba="dom") == "Púšťam Fun rádio všade. Reproduktor v obývačke neodpovedá."
    d.cakaj(60)
    assert d.states(KUCHYNA) == "playing" and d.zaznam()["stav"] == "hra" and not d.zaznam(DETSKA)
    assert d.povedane() == ["Fun rádio sa mi v detskej izbe nepodarilo pustiť. Skúsila som aj záložnú adresu."]


def test_zlu_adresu_spozna_do_desiatich_sekund_a_skusi_zaloznu():
    for ako in ("mrtve", "klamu", "pomaly"):
        d = Dom()
        (d.mrtve if ako == "mrtve" else d.klamu if ako == "klamu" else set()).add(EXPRES[0])
        d.povel("Pusti", co="radio", stanica="expres")
        if ako == "pomaly":                                                       # hrá, a až o päť sekúnd zistí, že adresa nejde
            d.cakaj(5)
            d.prerus(KUCHYNA)
        d.cakaj(30)
        casy = [t for t, s, _ in d.volania if s == "media_player.play_media"]
        assert d.pustene() == EXPRES and casy[1] - casy[0] <= 10, ako
        assert d.states(KUCHYNA) == "playing" and d.zaznam()["stav"] == "hra" and not d.povedane(), ako


def test_ked_nejde_ani_zalozna_adresa_povie_pravdu_a_v_noci_ju_napise():
    veta = ["Stanicu Európa 2 sa mi v kuchyni nepodarilo pustiť. Skúsila som aj záložnú adresu."]
    for teraz, povie, napise in ((p.TERAZ, veta, []), (VECER, [], veta)):
        d = Dom(teraz=teraz)
        d.mrtve |= set(STANICE["europa2"]["adresy"])
        assert d.povel("Pusti", co="radio", stanica="europa2") == "Púšťam stanicu Európa 2 v kuchyni."
        d.cakaj(600)
        assert (d.povedane(), d.napisane()) == (povie, napise)
        assert not d.zaznam() and len(d.pustene()) == 2 and d.states(KUCHYNA) == "idle"


def test_vysielanie_ktore_vypadne_prizna_ale_znova_ho_nepusti():
    prizna = ["Vysielanie stanice Rádio Expres sa v kuchyni prerušilo."]
    for po, kto, veta in ((20, None, prizna), (20, "aplikacia", []), (900, None, []), (900, "internet", prizna)):
        d = hra(Dom())
        d.cakaj(po)
        if kto == "internet":                                                     # najprv sa prehrávaču minie zásobník
            d._prehravac(KUCHYNA, "buffering")
            d.cakaj(5)
        d.prerus(KUCHYNA, kto=kto)
        d.cakaj(300)
        assert d.povedane() == veta and len(d.pustene()) == 1 and not d.zaznam(), (po, kto)


# --- vlastná hudba -----------------------------------------------------------------------------

def test_pesnicky_idu_po_sebe_a_neopakuju_sa():
    d = hra(Dom(), co="hudba")
    assert d.povel("CoHra").startswith("V kuchyni hrá Pieseň ")
    d.cakaj(6 * 190)
    assert len(d.pustene()) == 7 and len(set(d.pustene())) == 7 and not d.povedane()
    d.cakaj(190)
    assert len(d.pustene()) == 8 and d.pustene()[7] != d.pustene()[6]             # keď už boli všetky, začne odznova
    d.pesnicky = ()                                                               # priečinok medzitým zmizol
    d.cakaj(400)
    assert d.povedane() == ["Hudbu sa mi v kuchyni nepodarilo pustiť."] and not d.zaznam()


def test_vsade_hra_ta_ista_pesnicka_a_dalsia_plati_vsade():
    d = hra(Dom(), co="hudba", izba="dom")
    d.cakaj(200)
    assert d.pustene() == d.pustene(OBYVACKA) == d.pustene(DETSKA) and len(d.pustene()) == 2
    assert d.povel("Dalsia") == "Púšťam ďalšiu pesničku."
    d.cakaj(60)
    assert d.pustene() == d.pustene(OBYVACKA) == d.pustene(DETSKA) and len(set(d.pustene())) == 3
    assert d.povel("Zastav", "") == "Hrá v obývačke, v kuchyni a v detskej izbe. Ktorú miestnosť myslíte?"
    assert d.povel("Zastav", "", izba="dom") == "Hudba všade je vypnutá." and not d.zaznam() and not d.zaznam(DETSKA)


def test_zastavenu_pesnicku_dom_nepusti_znova():
    """Prehrávač zastavil človek alebo iný skript. Kto nehlási dĺžku pesničky, tomu sa verí, len keď ho nik nezastavil."""
    iny = f"c.{POVEDZ}"
    for dlzka, po, kto, dalej in ((180, 60, None, False), (180, 60, "aplikacia", False), (None, 60, "aplikacia", False),
                                  (None, 60, iny, False), (None, 60, "povel", False), (None, 10, None, False),
                                  (None, 180, None, True)):
        d = Dom()
        d.dlzka = dlzka
        hra(d, co="hudba")
        if po < 180:
            d.cakaj(po - 11)
            assert d.povel("Zastav") if kto == "povel" else not d.prerus(KUCHYNA, kto=kto)
        d.cakaj(200)
        assert (len(d.pustene()) > 1, bool(d.zaznam()), d.povedane()) == (dalej, dalej, []), (dlzka, po, kto)


def test_priecinok_je_prazdny_chyba_alebo_ho_cita_iny_prehravac():
    d = Dom()
    for d.pesnicky in ((), None):
        assert d.povel("Pusti", co="hudba") == "Priečinok s hudbou je prázdny alebo sa nedá prečítať."
    d.pesnicky = PESNICKY
    d.stavy[KUCHYNA]["atributy"]["supported_features"] = VSETKO - VIE["browse"]
    hra(d, co="hudba")


# --- ďalšia stanica a hlasitosť ----------------------------------------------------------------

def test_dalsia_stanica_ide_dookola_a_cudziu_hudbu_neprepina():
    d = hra(Dom(), stanica="fun")
    assert d.povel("Dalsia") == "Púšťam Rádio Vlna."
    d.cakaj(15)
    assert d.povel("Dalsia") == "Púšťam Rádio Slovensko."
    d.cakaj(15)
    d._prehravac(KUCHYNA, "playing", media_content_id="spotify:x", media_title="Iná")
    assert d.povel("Dalsia") == "Toto som nepustila ja, ďalšiu pustiť neviem." and d.povel("CoHra") == "V kuchyni hrá Iná."
    d.cakaj(300)
    assert not d.zaznam() and d.states(KUCHYNA) == "playing" and len(d.pustene()) == 3      # na cudziu hudbu zabudne


def test_hlasitost_na_povel_aj_pocas_rozhovoru():
    for smer, uroven, bude, slovom in (("tichsie", "", 0.4, "štyridsať"), ("hlasnejsie", "", 0.6, "šesťdesiat"),
                                       ("presne", 30, 0.3, "tridsať")):
        d = hra(Dom())
        d.zmen(JEDNOTKA, "listening")
        assert d.skutocna[KUCHYNA] == 0.15                                        # stíšená kvôli rozhovoru
        assert d.povel("Hlasitost", smer=smer, uroven=uroven) == f"Hlasitosť v kuchyni je {slovom}."
        d.zmen(JEDNOTKA, "idle")
        d.cakaj(120)
        assert d.skutocna[KUCHYNA] == bude, smer


def test_hlasitost_ktora_sa_nezmenila_prizna():
    d = hra(Dom())
    d.hluche = {KUCHYNA}
    assert d.povel("Hlasitost", smer="tichsie") == "Hlasitosť v kuchyni sa mi nepodarilo zmeniť."


# --- „to“ je, čo v izbe práve ide --------------------------------------------------------------

TV, TV2 = "media_player.vzor_tv", "media_player.vzor_tv2"


def s_televizorom(stav="playing", izba="kuchyna", druhy=None, roly=(TV, TV2)):
    """Dom s hudbou aj televízorom. Televízor je zvyčajne v izbe, kde povel zaznel."""
    def tv(stav, izba):
        return {"stav": stav, "oblast": f"vzor_{izba}", "atributy": {"device_class": "tv", "supported_features": 1 | 4 | 256,
                                                                     "volume_level": 0.4, "is_volume_muted": False}}
    d = Dom({TV: tv(stav, izba), TV2: tv(*(druhy or ("off", "obyvacka")))}, moduly=("hlas", "tv", "hudba"),
            profil=p.uprav(p.vzor(), roly={"tv.televizory": roly}))
    d.skutocna |= {TV: 0.4, TV2: 0.4}
    return d


@pytest.mark.parametrize("zamer, sloty, odpoved, stav, zvuk", [
    ("To", {"povel": "vypni"}, "Vypla som televízor v kuchyni.", "off", None),
    ("To", {"povel": "zastav"}, "Zastavila som to.", "paused", 0.4),
    ("Hlasitost", {"smer": "tichsie"}, "Stíšila som televízor v kuchyni.", "playing", 0.2),
    ("Hlasitost", {"smer": "hlasnejsie"}, "Zosilnila som televízor v kuchyni.", "playing", 0.5),
    ("Hlasitost", {"smer": "presne", "uroven": 30}, "Hlasitosť televízora je tridsať.", "playing", 0.3)])
def test_to_je_televizor_ked_v_izbe_hudba_nehra(zamer, sloty, odpoved, stav, zvuk):
    d = s_televizorom()
    assert d.povel(zamer, **sloty) == odpoved
    assert (d.states(TV), d.stavy[TV]["atributy"]["volume_level"]) == (stav, zvuk) and not d.hlasitosti()


def test_to_je_hudba_ked_v_izbe_hra_a_televizor_ostane():
    d = hra(s_televizorom())
    assert d.povel("Hlasitost", smer="tichsie") == "Hlasitosť v kuchyni je štyridsať."
    assert d.povel("To", povel="vypni") == "Hudba v kuchyni je vypnutá." and d.states(TV) == "playing"
    assert d.povel("To", povel="vypni") == "Vypla som televízor v kuchyni."                     # druhé „vypni to“ je už len televízor


def test_kto_povie_hudbu_tomu_dom_nestisi_televizor():
    d = s_televizorom()
    assert d.povel("Hlasitost", smer="tichsie", co="hudba") == "Teraz nič nehrá."
    assert d.povel("Zastav") == "Teraz nič nehrá." and d.stavy[TV]["atributy"]["volume_level"] == 0.4


def test_ked_v_izbe_nejde_nic_plati_jediny_televizor_a_pri_viacerych_sa_nehada():
    d = s_televizorom(izba="obyvacka")
    assert d.povel("To", povel="vypni", izba="kuchyna") == "V kuchyni teraz nič nehrá." and d.states(TV) == "playing"
    inde = "Tu nič nehrá, televízor ide v inej miestnosti. Povedzte aj miestnosť."
    assert d.povel("To", povel="vypni") == inde and d.states(TV) == "playing"                    # veta z kuchyne obývačku nevypne
    assert d.povel("To", povel="vypni", odkial="") == "Vypla som televízor v obývačke."      # z telefónu izbu nevie
    assert d.povel("To", povel="vypni") == "Teraz nič nehrá."
    d = s_televizorom(izba="obyvacka", druhy=("on", "spalna"))
    assert d.povel("To", povel="vypni", odkial="") == "Zapnutých je viac televízorov. Povedzte aj miestnosť."
    assert d.povel("To", povel="vypni", izba="spalna") == "Vypla som televízor v spálni." and d.states(TV) == "playing"


def test_film_na_televizore_ktory_je_aj_reproduktorom_nie_je_hudba():
    d = Dom(moduly=("hlas", "tv", "hudba"), profil=p.uprav(p.vzor(), roly={"tv.televizory": (KUCHYNA,)}))
    d.prerus(KUCHYNA, "playing")
    assert d.povel("To", povel="vypni") == "Vypla som televízor."
    d = Dom(moduly=("hlas", "tv", "hudba"), profil=p.uprav(p.vzor(), roly={"tv.televizory": (KUCHYNA,)}))
    assert hra(d).povel("To", povel="vypni") == "Hudba v kuchyni je vypnutá."


def test_vypni_to_v_dome_bez_televizora_a_pri_budiku():
    d = hra(Dom())
    assert d.povel("To", povel="vypni") == "Hudba v kuchyni je vypnutá."
    assert d.povel("To", povel="vypni") == "Teraz nič nehrá."
    d = s_budikom()
    d.cakaj(120)
    assert d.states(ZVONI) == "on" and "Práve zvoní budík." in d.povel("To", povel="vypni") and d.states(ZVONI) == "on"


# --- stíšenie pri rozhovore --------------------------------------------------------------------

def test_pri_rozhovore_stisi_a_potom_vrati():
    for krok in (0.01, 0.1):                                                      # aj prehrávač s hrubým krokom hlasitosti
        d = Dom()
        d.krok = krok
        hra(d)
        for stav in ("listening", "processing", "responding"):
            d.zmen(JEDNOTKA, stav)
            d.cakaj(4)
            assert d.skutocna[KUCHYNA] <= 0.2 and len(d.hlasitosti()) == 1
        d.zmen(JEDNOTKA, "idle")
        d.cakaj(5)
        assert abs(d.skutocna[KUCHYNA] - 0.5) <= krok / 2 and len(d.hlasitosti()) == 2 and d.skutocna[OBYVACKA] == 0.5, krok


def test_hlasitost_zmenenu_pocas_rozhovoru_necha():
    d = hra(Dom())
    d.zmen(JEDNOTKA, "listening")
    d.cakaj(4)
    d.nastav(KUCHYNA, 0.25)
    d.zmen(JEDNOTKA, "idle")
    d.cakaj(300)
    assert d.skutocna[KUCHYNA] == 0.25 and len(d.hlasitosti()) == 1


def test_stisenie_sa_vrati_aj_ked_hudba_medzitym_skonci_alebo_jednotka_zamrzne():
    d = hra(Dom())
    d.zmen(JEDNOTKA, "listening")
    assert d.povel("Zastav") == "Hudba v kuchyni je vypnutá." and not d.zaznam()
    d.zmen(JEDNOTKA, "idle")
    d.cakaj(5)
    assert d.skutocna[KUCHYNA] == 0.5
    d = hra(Dom())
    d.zmen(JEDNOTKA, "listening")
    d.cakaj(5)
    d.zmen(JEDNOTKA, "unavailable")
    d.restart()
    d.cakaj(120)
    assert d.skutocna[KUCHYNA] == 0.5 and d.states(KUCHYNA) == "playing"


def test_nic_neostane_napoly_ked_hociktory_povel_skonci_chybou():
    """Hudba v obývačke skončí v dohodnutom čase, v kuchyni sa po rozhovore vráti hlasitosť a pesnička sa pustí ďalšia."""
    def dej():
        d = Dom()
        d.dlzka = 60
        d.povel("Pusti", co="radio", stanica="expres", odkial="vzor_obyvacka")
        d.cakaj(12)
        d.povel("Pusti", co="hudba")
        d.cakaj(12)
        d.povel("VypniO", minuty=2, odkial="vzor_obyvacka")
        d.zmen(JEDNOTKA, "listening")
        d.cakaj(5)
        d.zmen(JEDNOTKA, "idle")
        d.cakaj(300)
        return d

    def slub(d, povel):
        sluzba, komu = povel or ("", None)
        if (sluzba, komu) != ("media_player.media_stop", OBYVACKA):
            assert d.states(OBYVACKA) != "playing" and not d.zaznam(OBYVACKA), "hrá aj po dohodnutom čase"
        assert not d.stavy[STAV]["atributy"]["stisene"] and d.skutocna[KUCHYNA] == 0.5, "ostala stíšená"
        if sluzba not in ("media_player.play_media", "media_player.browse_media"):
            assert len(d.pustene()) > 3 and d.zaznam()["stav"] in ("hra", "pusta"), d.pustene()
    p.kazdy_povel(dej, slub)


def test_nestisi_cudziu_hudbu_jednotku_ktora_je_reproduktorom_ani_televizor():
    d = hra(Dom())
    d._prehravac(KUCHYNA, "playing", media_content_id="spotify:x")
    d.zmen(JEDNOTKA, "listening")
    e = hra(Dom({JEDNOTKA: {"stav": "idle", "zariadenie": "z_kuchyna"}}))
    e.zmen(JEDNOTKA, "listening")
    assert not d.hlasitosti() and not e.hlasitosti()
    profil = p.uprav(p.vzor(), roly={**p.vzor().roly, "tv.televizory": (KUCHYNA,)})
    stisuje = {m: str(p.vypln(profil, "hudba", ("hlas", "hudba", *m))[0]["automation"]).count(JEDNOTKA) for m in ((), ("tv",))}
    assert stisuje[()] > 0 and stisuje[("tv",)] == 0                               # televízor stíši jeho modul


# --- hlásenie na reproduktore ------------------------------------------------------------------

def test_po_hlaseni_sa_hudba_vrati():
    for bez_obsahu, co in ((False, "radio"), (True, "radio"), (False, "hudba")):
        d = Dom(jednotky=False)
        d.bez_obsahu = bez_obsahu
        hra(d, co=co)
        for _ in range(2):
            d.cakaj(70)
            d.spusti("redimo_domov_povedz", text="Práčka je hotová.", miestnost="kuchyna")
            d.cakaj(20)
            assert d.states(KUCHYNA) == "playing" and d.zaznam()["stav"] == "hra", (bez_obsahu, co)
        assert len(d.pustene()) == 3 and d.povedane() == ["Práčka je hotová."] * 2 and not d.hlasitosti(), (bez_obsahu, co)


def test_hlasenie_v_celom_dome_vrati_vsade_rovnaku_pesnicku():
    d = hra(Dom(jednotky=False), co="hudba", izba="dom")
    d.spusti("redimo_domov_povedz", text="Večera je na stole.", miestnost="dom")
    d.cakaj(30)
    assert d.pustene() == d.pustene(OBYVACKA) == d.pustene(DETSKA) and len(d.pustene()) == 2
    assert {d.zaznam(e)["stav"] for e in (OBYVACKA, KUCHYNA, DETSKA)} == {"hra"}


def test_po_hlaseni_sa_nevrati_co_sa_vratit_nema():
    for pripad in ("noc", "pozastavena", "zastavena_pocas", "zastavena_pred", "hovorila_jednotka", "po_case"):
        d = hra(Dom(teraz=VECER if pripad == "noc" else p.TERAZ, jednotky=pripad == "hovorila_jednotka"))
        if pripad == "pozastavena":
            d.prerus(KUCHYNA, "paused", kto="aplikacia")
            d.cakaj(30)
        elif pripad in ("zastavena_pred", "hovorila_jednotka"):
            d.cakaj(100)
            d.prerus(KUCHYNA)
        elif pripad == "po_case":                                                 # čas uplynul práve počas hlásenia
            d.povel("VypniO", minuty=1)
            d.cakaj(57)
        d._skript(POVEDZ, {"text": "Pozor, vodu hlási kúpeľňa.", "miestnost": "kuchyna", "naliehave": True})
        d.cakaj(5)
        if pripad == "zastavena_pocas":                                          # reproduktor už dohovoril, hudba ešte nehrá
            assert d.states(KUCHYNA) == "idle" and d.povel("Zastav") == "Hudba v kuchyni je vypnutá."
        d.cakaj(900)
        assert len(d.pustene()) == 1 and d.states(KUCHYNA) != "playing" and d.povedane(), pripad
        assert not d.zaznam() or pripad == "pozastavena", pripad


def test_povel_pocas_hlasenia_ho_neprerusi():
    d = Dom(jednotky=False)
    d._skript(POVEDZ, {"text": "Pozor, vodu hlási kúpeľňa.", "miestnost": "kuchyna", "naliehave": True})
    d.cakaj(2)
    d.povel("Pusti", co="radio", stanica="expres")
    d.cakaj(1)
    assert d.states(KUCHYNA) == "playing" and not d.pustene()
    d.cakaj(25)
    assert d.pustene() == EXPRES[:1] and d.zaznam()["stav"] == "hra"


def poplach(d, kolko=1, trva=40):
    """Dlhé hlásenia za sebou na reproduktore v kuchyni. Počas nich sa mu nesmie poslať nič, čo ich pretne."""
    def rec(_, e, data):
        e = data["media_player_entity_id"]
        d.beh[e] = d.beh.get(e, 0) + 1
        d._prehravac(e, "playing", **({} if d.bez_obsahu else {"media_content_id": "http://ha/api/tts_proxy/x.mp3"}))
        d._o(e, trva, lambda: d._prehravac(e, "idle"))
    d.sluzby["tts.speak"] = rec
    for _ in range(kolko):
        d._skript(POVEDZ, {"text": "Pozor, vodu hlási kúpeľňa. " * 20, "miestnost": "kuchyna", "naliehave": True})
    d._bez()


def pretate(d, trva=40):
    """Povely, ktoré reproduktor v kuchyni dostal, kým na ňom hovoril dom."""
    from itertools import pairwise
    rec = [t for t, s, _ in d.volania if s == "tts.speak"]
    konce = [min(x, y) for x, y in pairwise([*rec, 1e9])] if rec else []
    return [(t, s) for t, s, u in d.volania if KUCHYNA in (u.get("entity_id") or ()) and s.startswith("media_player.")
            and s != "media_player.volume_set" and any(z <= t < z + trva for z in konce)]


@pytest.mark.parametrize("bez_obsahu", [False, True], ids=["", "nehlasi_co_hra"])
def test_hudba_pocka_aj_na_dlhe_hlasenie(bez_obsahu):
    d = Dom(jednotky=False)
    d.bez_obsahu = bez_obsahu
    poplach(d, 3)
    d.cakaj(2)
    assert d.povel("Pusti", co="radio", stanica="expres") == "Púšťam Rádio Expres v kuchyni."
    while d.states(POVEDZ) == "on":
        assert not d.pustene(), "hudba pretla hlásenie"
        d.cakaj(1)
    assert (d.teraz - d.zaciatok).total_seconds() > 100 and not pretate(d)
    d.cakaj(15)
    assert d.pustene() == EXPRES[:1] and d.zaznam()["stav"] == "hra" and d.states(KUCHYNA) == "playing"


@pytest.mark.parametrize("po", [0.5, 5])
def test_zalozna_adresa_ani_prva_nepretnu_hlasenie_ktore_zacalo_medzitym(po):
    """Hlásenie príde, keď sa stará hudba zastavuje, alebo keď sa zisťuje, že prvá adresa nejde."""
    d = hra(Dom(jednotky=False), stanica="fun")
    d.mrtve.add(EXPRES[0])
    d.povel("Pusti", co="radio", stanica="expres")
    if po < 1:
        d.hluche = {KUCHYNA}                                                      # stará hudba ešte chvíľu dohráva
    d.cakaj(po)
    d.hluche = set()
    poplach(d, 2)
    d.cakaj(90)
    assert not pretate(d) and d.povedane() and d.states(POVEDZ) == "off"
    d.cakaj(40)
    assert d.pustene()[-1] == EXPRES[1] and d.zaznam()["stav"] == "hra"


@pytest.mark.parametrize("bez_obsahu", [False, True], ids=["", "nehlasi_co_hra"])
@pytest.mark.parametrize("ako", ["povel", "po_case"])
def test_koniec_hudby_nepretne_hlasenie(ako, bez_obsahu):
    d = Dom(jednotky=False)
    d.bez_obsahu = bez_obsahu
    hra(d)
    if ako == "po_case":
        d.povel("VypniO", minuty=1)
        d.cakaj(40)
    poplach(d)
    d.cakaj(5)
    if ako == "povel":
        assert d.povel("Zastav") == "Hudba v kuchyni skončí hneď po hlásení."
    d.cakaj(300)
    assert not pretate(d) and d.states(KUCHYNA) != "playing" and not d.zaznam() and len(d.pustene()) == 1


@pytest.mark.parametrize("bez_obsahu", [False, True], ids=["", "nehlasi_co_hra"])
@pytest.mark.parametrize("zamer, sloty", [("Zastav", {}), ("Pusti", {"co": "radio", "stanica": "fun"})], ids=["zastav", "pusti"])
def test_hudba_nepretne_hlasenie_ktore_trva_dlhsie_nez_odhad(zamer, sloty, bez_obsahu):
    """Dom odhadol 44 sekúnd, reproduktor hovorí 80. Stop ani nová hudba dovtedy neprídu, potom áno."""
    d = Dom(jednotky=False)
    d.bez_obsahu = bez_obsahu
    hra(d)
    poplach(d, trva=80)
    d.cakaj(5)
    d.povel(zamer, **sloty)
    d.cakaj(120)
    assert not pretate(d, 80) and d.states(POVEDZ) == "off"
    assert (d.states(KUCHYNA) == "playing") is (zamer == "Pusti") and len(d.pustene()) == (2 if zamer == "Pusti" else 1)


def test_zastavenie_nezoberie_hlasenie_ktore_reproduktor_este_len_nacitava():
    """Hlas sa pripravuje tri sekundy. Prehrávač dovtedy hlási hudbu, hoci dom už hovorí."""
    d = hra(Dom(jednotky=False))

    def rec(_, e, data):
        d.naplanuj(3, lambda: d._prehravac(KUCHYNA, "playing", media_content_id="http://ha/api/tts_proxy/x.mp3"))
        return p.Trva(3)
    d.sluzby["tts.speak"] = rec
    d._skript(POVEDZ, {"text": "Pozor, dym v kuchyni. " * 20, "miestnost": "kuchyna", "naliehave": True})
    d.cakaj(1)
    d.povel("Zastav")
    d.cakaj(20)
    assert d.states(POVEDZ) == "on" and d.states(KUCHYNA) == "playing" and not d.sluzby_volane("media_player.media_stop")
    d.cakaj(60)
    assert d.states(KUCHYNA) == "idle" and not d.zaznam()


def test_hlasitost_sa_da_zmenit_aj_pocas_hlasenia():
    d = hra(Dom(jednotky=False))
    poplach(d)
    d.cakaj(5)
    assert d.povel("Hlasitost", smer="presne", uroven=30) == "Hlasitosť v kuchyni je tridsať."


def test_zastavenie_po_hlaseni_nezoberie_hudbu_ktoru_medzitym_niekto_pustil():
    d = hra(Dom(jednotky=False))
    poplach(d)
    d.cakaj(5)
    d.povel("Zastav")
    d.povel("Pusti", co="radio", stanica="fun")
    d.cakaj(120)
    assert d.states(KUCHYNA) == "playing" and d.zaznam()["stanica"] == "fun" and not pretate(d)


# --- budík -------------------------------------------------------------------------------------

def s_budikom(ktory=""):
    """Budík v kuchyni zazvoní o deväťdesiat sekúnd. V jednej izbe ich môže byť viac, ďalší má v mene _druhy."""
    profil = p.uprav(p.vzor(), roly={**p.vzor().roly, "budik.reproduktor": (KUCHYNA,)})
    d = Dom(profil=profil, moduly=("hlas", "hudba", "budik"), jednotky=False, teraz=p.TERAZ.replace(hour=6, minute=28, second=30))
    b = "redimo_domov_budik_"
    for e, stav in ((f"input_select.{b}opakovanie_kuchyna{ktory}", "raz"), (f"input_datetime.{b}cas_kuchyna{ktory}", "06:30:00"),
                    (f"input_datetime.{b}najblizsie_kuchyna{ktory}", "2026-01-14 06:30:00")):
        d.stavy[e] = d._stav(stav)
    return d


@pytest.mark.parametrize("ktory", ["", "_druhy"])
def test_budik_ma_reproduktor_pre_seba_a_hudbu_po_nom_dom_nepusti(ktory):
    d = hra(s_budikom(ktory))
    d.cakaj(100)
    assert d.states(ZVONI + ktory) == "on" and "budik.wav" in d.pustene()[-1]
    n = len(d.volania)
    assert d.povel("Pusti", "vzor_obyvacka", co="radio") == "Práve zvoní budík, hudbu teraz nepustím."
    d.zmen(KUCHYNA, "idle")                                                       # aj v prestávke melódie
    for zamer in ("Pusti", "Zastav", "Dalsia"):
        assert d.povel(zamer) == "Práve zvoní budík. Vypnete ho vetou: vypni budík."
    d.cakaj(60)
    assert d.states(ZVONI + ktory) == "on" and not d.zaznam() and not d.pustene(OBYVACKA)
    d.povedz("RedimoDomovBudikVypni", co="vypni", preferred_area_id="vzor_kuchyna")
    d.cakaj(900)
    assert all("budik.wav" in x for x in d.pustene(od=n)) and d.states(KUCHYNA) == "idle" and d.skutocna[KUCHYNA] == 0.5


def test_pustanie_ktore_zastihne_budik_sa_zrusi():
    d = s_budikom()
    d.cakaj(88)
    d.mrtve.add(EXPRES[0])
    d.povel("Pusti", co="radio", stanica="expres")
    d.cakaj(60)
    assert EXPRES[1] not in d.pustene() and d.states(ZVONI) == "on" and not d.zaznam()


# --- koniec ------------------------------------------------------------------------------------

def test_zastavi_tym_co_prehravac_pozna_a_neuspech_prizna():
    zaklad = VSETKO - VIE["stop"] - VIE["pause"] - VIE["turn_off"]
    for vie, stav in (("stop", "idle"), ("pause", "paused"), ("turn_off", "off"), (None, "playing")):
        d = hra(Dom(vie=zaklad + VIE.get(vie, 0)))
        veta = "Hudba v kuchyni je vypnutá." if vie else "Hudbu v kuchyni sa mi nepodarilo vypnúť."
        assert (d.povel("Zastav"), d.states(KUCHYNA), d.chyby) == (veta, stav, []), vie
        d.cakaj(300)
        assert bool(d.zaznam()) == (vie is None) and len(d.pustene()) == 1, vie
        d._prehravac(KUCHYNA, "playing", media_content_id="spotify:x")            # hudbu z telefónu zastaví tiež
        assert d.povel("Zastav") == veta, vie


def test_zastav_vsade_s_jednym_neposlusnym_nepusti_inde_dalsiu_pesnicku():
    d = Dom()
    d.dlzka = None                                                                # vtedy sa koniec od zastavenia nedá rozoznať
    d.hluche = {DETSKA}
    hra(d, co="hudba", izba="dom")
    d.cakaj(60)
    assert d.povel("Zastav", izba="dom") == "Hudbu v detskej izbe sa mi nepodarilo vypnúť."
    d.cakaj(300)
    assert len(d.pustene()) == len(d.pustene(OBYVACKA)) == 1 and d.states(KUCHYNA) == d.states(OBYVACKA) == "idle"


def test_zastav_plati_aj_kym_sa_hudba_len_pusta():
    d = Dom()
    d.povel("Pusti", co="radio", stanica="expres")
    d.zmen(KUCHYNA, "buffering")
    assert d.povel("Zastav") == "Hudba v kuchyni je vypnutá."
    d.cakaj(2)
    d.zmen(KUCHYNA, "playing")                                                    # povel na hranie prehrávač dostal skôr
    d.cakaj(1)
    assert d.states(KUCHYNA) == "idle"
    d.cakaj(300)
    assert d.states(KUCHYNA) == "idle" and len(d.pustene()) == 1 and not d.zaznam() and not d.povedane()


def test_vypne_sa_po_dohodnutom_case_aj_po_restarte_cez_polnoc_a_zmenu_casu():
    # Štyri hodiny sú viac než koniec bez zásahu, dohoda má prednosť.
    for teraz, minuty, veta in ((p.TERAZ, 240, "o desiatej"), (VECER.replace(minute=50), 20, "o dvanástej desať"),
                                (datetime(2026, 3, 29, 1, 30, tzinfo=ZoneInfo("Europe/Bratislava")), 60, "o pol štvrtej")):
        d = hra(Dom(teraz=teraz))
        assert d.povel("VypniO", minuty=minuty) == f"Hudbu v kuchyni vypnem {veta}."
        d.restart()
        d.cakaj(minuty * 60 - 90)
        assert d.states(KUCHYNA) == "playing", veta
        d.cakaj(180)
        assert d.states(KUCHYNA) == "idle" and not d.zaznam() and not d.povedane(), veta


def test_po_case_bez_zasahu_skonci_sama():
    d = hra(Dom())
    d.cakaj(100 * 60)
    d.nastav(KUCHYNA, 0.4)                                                        # človek je pri reproduktore, čas beží odznova
    d.cakaj(179 * 60)
    assert d.states(KUCHYNA) == "playing"
    d.cakaj(3 * 60)
    assert d.states(KUCHYNA) == "idle" and not d.zaznam() and not d.povedane()
    d = hra(Dom())
    d._prehravac(KUCHYNA, "playing", media_content_id="spotify:x")
    d.cakaj(200 * 60)
    assert d.states(KUCHYNA) == "playing"                                         # cudziu hudbu nezastaví


def test_ked_sa_hudba_v_dohodnutom_case_neda_vypnut_raz_to_napise():
    d = hra(Dom())
    d.povel("VypniO", minuty=1)
    d.hluche = {KUCHYNA}
    d.cakaj(300)
    assert d.napisane() == ["Hudbu v kuchyni sa mi nepodarilo vypnúť."] and d.states(KUCHYNA) == "playing"
    d.hluche = set()
    d.cakaj(70)
    assert d.states(KUCHYNA) == "idle" and not d.zaznam()


# --- noc a tichý režim -------------------------------------------------------------------------

def test_strop_plati_od_zaciatku_noci_a_hned_po_zapnuti_ticheho_rezimu():
    d = hra(Dom(teraz=VECER.replace(hour=21, minute=55)), izba="dom")
    d.nastav(OBYVACKA, 0.1)
    d.cakaj(10 * 60)
    assert (d.skutocna[KUCHYNA], d.skutocna[OBYVACKA]) == (0.25, 0.1) and len(d.hlasitosti()) == 1
    d = hra(Dom())
    d.spusti("redimo_domov_povedz", text="Práčka je hotová.", miestnost="kuchyna")   # po ňom človek povie: buď ticho
    d.cakaj(5)
    d.zmen(TICHO, "on")
    assert d.skutocna[KUCHYNA] == 0.25
    d.zmen(TICHO, "off")
    d.cakaj(300)
    assert d.skutocna[KUCHYNA] == 0.25 and not d.zaznam()["strop"]                # sama nezosilní


def test_kym_je_niekto_hore_ani_v_noci_nestisi_ani_neskonci():
    bdenie = "sensor.redimo_domov_bdenie"
    d = hra(Dom({bdenie: {"stav": "hore", "atributy": {"pokoj": 0}}}, VECER.replace(hour=21, minute=55)))
    d.cakaj(65 * 60)
    assert d.skutocna[KUCHYNA] == 0.5 and not d.hlasitosti()                      # je jedenásť a ľudia sa bavia
    assert d.povel("Hlasitost", smer="hlasnejsie") == "Hlasitosť v kuchyni je šesťdesiat."
    d.cakaj(200 * 60)
    assert d.states(KUCHYNA) == "playing"                                         # tri hodiny sa hudby nikto nedotkol
    d.zmen(bdenie, "pokoj", pokoj=int(d.teraz.timestamp()))
    d.cakaj(70)
    assert d.states(KUCHYNA) == "idle"
    d = hra(Dom({bdenie: {"stav": "hore", "atributy": {"pokoj": 0}}}, VECER))
    d.zmen(bdenie, "pokoj", pokoj=int(d.teraz.timestamp()))
    d.cakaj(70)
    assert d.skutocna[KUCHYNA] == 0.25 and d.states(KUCHYNA) == "playing"         # dom utíchol, hudba hrá ďalej, len tichšie
    d = hra(Dom({bdenie: {"stav": "hore", "atributy": {"pokoj": 0}}}, VECER))
    d.povel("VypniO", minuty=2)
    d.cakaj(190)
    assert d.states(KUCHYNA) == "idle"                                            # dohodnutý čas nečaká na nič


def test_v_noci_povel_nad_strop_neprida_ale_rukou_nastavene_ostane():
    d = hra(Dom(teraz=VECER), co="hudba")
    assert d.skutocna[KUCHYNA] == 0.25
    assert d.povel("Hlasitost", smer="presne", uroven=60) == "Teraz hrám najviac na dvadsaťpäť."
    d.nastav(KUCHYNA, 0.5)
    d.zmen(JEDNOTKA, "listening")                                                 # ani rozhovor, ani ďalšia pesnička to nezmení
    d.cakaj(4)
    d.zmen(JEDNOTKA, "idle")
    d.cakaj(400)
    assert d.skutocna[KUCHYNA] == 0.5 and len(d.pustene()) > 1
    assert d.povel("Hlasitost", smer="hlasnejsie") == "Teraz hrám najviac na dvadsaťpäť." and d.skutocna[KUCHYNA] == 0.5
    assert d.povel("Hlasitost", smer="tichsie") == "Hlasitosť v kuchyni je štyridsať."


def test_vypnuty_prehravac_v_noci_nezarve_a_tichy_nezosilni():
    for bolo, bude in ((0.6, 0.25), (0.1, 0.1)):                                  # vypnutý hlasitosť nehlási
        d = Dom(teraz=VECER, stav="off")
        d.skutocna[KUCHYNA] = bolo
        d.povel("Pusti", co="radio", stanica="vlna")
        d.cakaj(1.5)
        assert d.states(KUCHYNA) == "playing" and d.skutocna[KUCHYNA] == bude, bolo
        d.cakaj(20)
        assert d.skutocna[KUCHYNA] == bude and len(d.hlasitosti()) == (bolo > 0.25), bolo


# --- reštart -----------------------------------------------------------------------------------

def test_po_restarte_nic_nepusti():
    for pripad in ("stichla", "pustala_sa", "bola_nedostupna"):
        d = hra(Dom(), co="hudba")
        if pripad == "pustala_sa":
            d.povel("Dalsia")
            d.cakaj(0.5)
        d.beh[KUCHYNA] = 99
        d._prehravac(KUCHYNA, "unavailable" if pripad == "bola_nedostupna" else "idle")
        n = len(d.pustene())
        d.restart()
        d.cakaj(120)
        if pripad == "bola_nedostupna":
            assert d.zaznam() and d.states(KUCHYNA) == "unavailable"
            d.zmen(KUCHYNA, "idle")
            d.cakaj(150)
        assert len(d.pustene()) == n and not d.zaznam() and not d.povedane(), pripad


def test_po_restarte_hudba_ktora_hra_pokracuje_dalsou_pesnickou():
    d = hra(Dom(), co="hudba")
    d.restart()
    d.cakaj(220)
    assert len(d.pustene()) == 2 and d.states(KUCHYNA) == "playing" and d.zaznam()["stav"] == "hra"


# --- zoznam staníc -----------------------------------------------------------------------------

def test_stanice_domacnosti_nahradia_a_doplnia_povodne():
    profil = s_udajmi({"id": "expres", "meno": "Náš expres", "vyslovnosti": ["náš"], "adresy": ["https://radio.example/a.mp3"]},
                      {"id": "vzor", "meno": "Rádio Vzor", "adresy": "https://radio.example/b.mp3"},
                      {"id": "ine", "meno": "fun RÁDIO", "adresy": ["http://radio.example/c.mp3", "https://radio.example/d.mp3"]})
    d = hra(Dom(profil=profil, stanice=None))
    assert d.pustene() == ["https://radio.example/a.mp3"] and d.povel("CoHra") == "V kuchyni hrá Náš expres."
    balik, vety = p.vypln(profil, "hudba", ("hlas", "hudba"))
    mena = balik["input_select"]["redimo_domov_hudba_stanica"]["options"]
    assert mena[:3] == ["Náš expres", "Rádio Vzor", "fun RÁDIO"] and not {"Rádio Expres", "Fun rádio"} & set(mena)
    slova = vety["lists"]["redimo_domov_hudba_stanica"]["values"]
    assert {v["out"] for v in slova} == set(balik["script"]["redimo_domov_hudba_pusti"]["variables"]["STANICE"])
    assert {"vzor", "náš", "náš expres"} <= {v["in"] for v in slova}


def test_chybu_v_zozname_vypise_slovami():
    dobra = {"id": "vzor", "meno": "Vzor", "adresy": ["https://radio.example/a.mp3"]}
    for zmena in ({"adresy": []}, {"id": "7"}, {"id": "Vzor č"}, {"meno": ""}, {"adresy": ["radio.example/a.mp3"]}, None):
        stanice = [dobra, dobra] if zmena is None else [{**dobra, **zmena}]
        with pytest.raises(km.ChybaModulu, match="V súbore moduly/hudba.json opravte stanicu"):
            p.vypln(s_udajmi(*stanice), "hudba", ("hlas", "hudba"))


def test_povodnych_stanic_je_najviac_desat_a_jedina_staci():
    balik, vety = p.vypln(p.vzor(), "hudba", ("hlas", "hudba"))
    stanice = balik["script"]["redimo_domov_hudba_pusti"]["variables"]["STANICE"]
    assert 1 <= len(stanice) <= 10 and all(s["adresy"][0].startswith("https://") for s in stanice.values())
    assert {v["out"] for v in vety["lists"]["redimo_domov_hudba_stanica"]["values"]} == set(stanice)
    d = hra(Dom(stanice={"expres": STANICE["expres"]}), stanica="")
    assert d.povel("CoHra") == "V kuchyni hrá Rádio Expres." and d.povel("Dalsia") == "Mám len jednu stanicu."


def test_dom_bez_reproduktorov_povie_ze_nema_na_com_hrat():
    d = Dom(profil=p.chudobna())
    for zamer in ("Pusti", "Dalsia", "Zastav", "CoHra"):
        assert d.povel(zamer) == "V dome nemám žiadny reproduktor."


def test_strazca_skripty_pre_hlas_pusti_aj_so_vsetkym_co_spustaju():
    moduly = km.nacitaj_moduly()
    profil = p.bohata(moduly)
    plan = km.rozvrh(profil, moduly)
    skripty = km.skripty_modulov(plan, km.subory_domacnosti(profil, moduly, plan, p.HLAS)[0])
    assert set(moduly["hudba"].pre_ai) <= set(km.skripty_pre_ai(moduly, plan, skripty))
