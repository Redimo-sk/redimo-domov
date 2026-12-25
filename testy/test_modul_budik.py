"""Správanie modulu budik vo virtuálnom čase: nastavenie, budenie, náhrady, reštart, svitanie a melódia."""
import importlib.util
import io
import wave
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import pytest

from testy import pomoc_moduly as p
from testy.pomoc_moduly import Dom, uprav, vzor

DOMA = ZoneInfo("Europe/Bratislava")
STREDA = datetime(2026, 1, 14, tzinfo=timezone.utc)
VECER, RANO = STREDA.replace(hour=22), STREDA.replace(hour=6, minute=29)
OBYVACKA, DETSKA, KUCHYNA = (f"media_player.vzor_reproduktor_{x}" for x in ("obyvacka", "detska", "kuchyna"))
SATELIT = "media_player.vzor_satelit"             # prehrávač na hlasovej jednotke v obývačke
LAMPA = "light.vzor_lampa"
MELODIA = "media-source://media_source/local/redimo_domov/budik.wav"
STANICA = "https://example.com/stanica.mp3"
B = "redimo_domov_budik_"
PREDTYM = f"sensor.{B}predtym"


class Cas(datetime):
    """Hodiny, ktoré cez jesennú zmenu idú ako naozaj. Obyčajný súčet by z druhej hodiny urobil znova prvú."""

    def __add__(self, o):
        x = (datetime.fromtimestamp(self.timestamp(), timezone.utc) + o).astimezone(self.tzinfo)
        return Cas(x.year, x.month, x.day, x.hour, x.minute, x.second, x.microsecond, x.tzinfo, fold=x.fold)


def zmen_svetlo(dom, e, stav, **atributy):
    """V Home Assistante sa čas poslednej zmeny obnoví aj pri zmene jasu, Dom ho mení len so stavom."""
    dom._zmen(e, stav, atributy)
    dom.stavy[e]["zmenene"] = dom.teraz


class Zvuk:
    """Reproduktory: melódia hrá deväť sekúnd, rádio stále. Nemý reproduktor povel prijme, ale nehrá.
    Keď hlasi je False, reproduktor po zapnutí hlasitosť nehlási."""

    def __init__(self, nemy=(), radio=True, subor=True, hlasi=True):
        self.hlasi = hlasi
        self.nemy, self.radio, self.subor, self.rec, self.beh = set(nemy), radio, subor, True, {}

    def hraj(self, dom, e, data):
        self.beh[e] = beh = self.beh.get(e, 0) + 1
        melodia = data["media_content_id"] == MELODIA
        if e in self.nemy or not (self.subor if melodia else self.radio):
            return
        def stav(s):
            return lambda: self.beh[e] == beh and dom.states(e) != "unavailable" and dom._zmen(e, s)
        dom.naplanuj(1, stav("playing"))
        if melodia:
            dom.naplanuj(10, stav("idle"))

    def ticho(self, dom, e, data):
        self.beh[e] = self.beh.get(e, 0) + 1
        dom._zmen(e, "idle")

    def zapni(self, dom, e, data):
        dom._zmen(e, "idle", {"volume_level": 0.55} if self.hlasi else {})

    def stis(self, dom, e, data):
        dom._zmen(e, dom.states(e), {"is_volume_muted": data["is_volume_muted"]})

    def hlasitost(self, dom, e, data):
        dom._zmen(e, dom.states(e), {"volume_level": data["volume_level"]})

    def svetlo(self, dom, e, data):
        zmen_svetlo(dom, e, "on", **({"brightness": round(data["brightness_pct"] * 2.55)} if "brightness_pct" in data else {}))

    def povedz(self, dom, e, data):
        dom._zmen(e, "responding")
        dom.naplanuj(3, lambda: dom._zmen(e, "idle"))

    def vyslov(self, dom, e, data):
        if self.rec:
            ciel = data["media_player_entity_id"]
            dom._zmen(ciel, "playing")
            dom.naplanuj(3, lambda: dom._zmen(ciel, "idle"))

    def sluzby(self):
        return {"tts.speak": self.vyslov, "media_player.play_media": self.hraj, "media_player.media_stop": self.ticho, "media_player.turn_on": self.zapni,
                "media_player.volume_set": self.hlasitost, "media_player.volume_mute": self.stis, "light.turn_on": self.svetlo, "assist_satellite.announce": self.povedz}


def profil(*reproduktory, svetla=(), **polia):
    roly = {**vzor().roly, "budik.reproduktor": reproduktory or (OBYVACKA,)}
    return uprav(vzor(), roly={**roly, **({"budik.svetlo": svetla} if svetla else {})}, **polia)


def dom(teraz=VECER, prof=None, zvuk=None, satelit=False, stavy=None, **pomocnici):
    """Domácnosť s budíkom; pomocníci sú mená bez predpony, napríklad opakovanie_obyvacka="raz"."""
    prof = prof or profil()
    zvuk = zvuk or Zvuk()
    zariadenia = {m.reproduktor: {"stav": "idle", "atributy": {"volume_level": 0.3}, "oblast": m.oblast_ha}
                  for m in prof.miestnosti if m.reproduktor}
    zariadenia |= {m.satelit: {"stav": "idle", "oblast": m.oblast_ha, "zariadenie": "z_" + m.id} for m in prof.miestnosti if m.satelit}
    if satelit:
        zariadenia[SATELIT] = {"stav": "idle", "atributy": {"volume_level": 0.6}, "zariadenie": "z_obyvacka"}
    d = Dom(prof, {**zariadenia, "tts.piper": "unknown", "tts.vzor_hlas": "unknown", **(stavy or {})}, teraz,
            moduly=("hlas", "budik"), sluzby=zvuk.sluzby())
    for meno, stav in pomocnici.items():
        d.stavy[entita(meno)] = d._stav(str(stav))
    d.zvuk = zvuk
    return d


def entita(meno):
    druh = {"opakovanie": "input_select", "sviatky": "input_select", "zvoni": "input_boolean", "radio": "input_boolean",
            "otazka": "input_boolean", "stanica": "input_text", "pre": "input_text",
            "cas": "input_datetime", "najblizsie": "input_datetime", "vynechat": "input_datetime"}
    return f"{druh.get(meno.split('_')[0], 'input_number')}.{B}{meno}"


def rano(opak="každý deň", teraz=RANO, izba="obyvacka", **k):
    """Budík o pol siedmej, je minúta pred ním."""
    return dom(teraz, **{f"opakovanie_{izba}": opak, f"cas_{izba}": "06:30:00",
                         f"najblizsie_{izba}": f"{teraz:%Y-%m-%d} 06:30:00", **k})


def stav(d, meno, izba="obyvacka"):
    return d.states(entita(f"{meno}_{izba}"))


def hlasitost(d, e=OBYVACKA):
    return d.stavy[e]["atributy"]["volume_level"]


def predtym(d, izba="obyvacka"):
    """Reproduktory, na ktorých hral budík, a čo sa na nich má vrátiť."""
    return d.stavy[PREDTYM]["atributy"]["povodne"].get(izba) or {}


def restart(d, pred=0):
    """Home Assistant naštartoval; pomocníkov načítal pred toľkými sekundami."""
    for e in d.stavy:
        if e.startswith("input_"):
            d.stavy[e]["zmenene"] = d.teraz - timedelta(seconds=pred)
    d.start()


def pustene(d):
    """Čo sa kde pustilo: [(sekunda, reproduktor, adresa)]."""
    return [(t, u["entity_id"][0], u["media_content_id"]) for t, s, u in d.volania if s == "media_player.play_media"]


def udalosti(d):
    return [u for _, u in d.sluzby_volane(f"event.{B}zastaveny")]


def napisane(d):
    return [u["message"] for _, u in d.sluzby_volane("persistent_notification.create")]


def hovorili(d):
    return {u["entity_id"][0] for _, u in d.sluzby_volane("assist_satellite.announce")}


def povedane(d):
    return [t for t, s, _ in d.volania if s == "assist_satellite.announce"]


def povel(d, zamer, **sloty):
    return d.povedz("RedimoDomovBudik" + zamer, **sloty)


def nastav(d, **udaje):
    """Povel z rozhovoru: skript priamo, čas je presný."""
    beh = d._skript(f"script.{B}nastav", udaje)
    d.cakaj(5)
    return beh["odpoved"]


# --- nastavenie --------------------------------------------------------------------------------

@pytest.mark.parametrize("teraz, sloty, kedy, veta", [
    (VECER, {"cas": "06:30"}, "2026-01-15 06:30:00", "Dobre, zobudím vás zajtra o pol siedmej ráno."),
    (STREDA.replace(hour=13), {"cas": "03:00"}, "2026-01-14 15:00:00", "Dobre, zobudím vás dnes o tretej popoludní."),
    (VECER, {"cas": "06:00", "minuta": 30}, "2026-01-15 06:30:00", "zajtra o pol siedmej ráno"),
    (VECER, {"cas": "12:30"}, "2026-01-15 00:30:00", "zajtra o pol jednej v noci"),
    (STREDA.replace(hour=10), {"cas": "06:00", "den": "zajtra"}, "2026-01-15 06:00:00", "zajtra o šiestej ráno"),
    (STREDA.replace(hour=0, minute=30), {"cas": "06:00", "den": "zajtra"}, "2026-01-14 06:00:00", "dnes o šiestej ráno"),
    (VECER, {"cas": "07:00", "cast": "vecer"}, "2026-01-15 19:00:00", "zajtra o siedmej večer"),
    (VECER, {"cas": "02:00", "cast": "noc"}, "2026-01-15 02:00:00", "zajtra o druhej v noci"),
    (VECER, {"cas": "18:00"}, "2026-01-15 18:00:00", "zajtra o šiestej večer"),
    (VECER.replace(minute=0, second=40), {"minuty": 20}, "2026-01-14 22:21:00", "dnes o desiatej dvadsaťjeden v noci"),
    (VECER.replace(hour=23, minute=50), {"minuty": 20}, "2026-01-15 00:10:00", "zajtra o dvanástej desať v noci"),
    (datetime(2026, 3, 29, 1, 50, tzinfo=DOMA), {"minuty": 20}, "2026-03-29 03:10:00", "dnes o tretej desať v noci"),
])
def test_zvoli_najblizsi_cas_a_povie_ho_cely(teraz, sloty, kedy, veta):
    d = dom(teraz)
    assert veta in povel(d, "Nastav", **sloty)
    assert (stav(d, "najblizsie"), stav(d, "opakovanie"), stav(d, "cas")) == (kedy, "raz", kedy[11:])


def test_opakovany_budik_je_ranny_a_cez_vikend_nezvoni():
    piatok = STREDA.replace(day=16, hour=13)
    d = dom(piatok)
    assert povel(d, "Nastav", cas="06:00", opakovanie="pracovné dni") == (
        "Dobre, budík je na pracovné dni o šiestej ráno. Prvý raz zazvoní v pondelok.")
    assert stav(d, "najblizsie") == "2026-01-19 06:00:00"
    d.cakaj(5)
    assert stav(d, "najblizsie") == "2026-01-19 06:00:00", "prepočet po zmene nesmie povel prepísať"


def test_rozhovor_dava_presny_cas_a_zlemu_neveri():
    d = dom(STREDA.replace(hour=13))
    assert nastav(d, cas="06:30")["ok"]
    assert stav(d, "najblizsie") == "2026-01-15 06:30:00"
    for zle in ({"cas": "o siedmej"}, {"cas": "25:00"}, {}, {"cas": "10:00", "den": "dnes"}):
        odpoved = nastav(d, **zle)
        assert not odpoved["ok"] and "nemenila" in odpoved["veta"]
    assert stav(d, "najblizsie") == "2026-01-15 06:30:00"


def test_neslubi_co_neplati():
    d = dom(stavy={OBYVACKA: "unavailable"})
    assert "Reproduktor však teraz neodpovedá, skontrolujte ho." in povel(d, "Nastav", cas="06:30")
    d.pokazene.add(entita("najblizsie_obyvacka"))
    assert povel(d, "Nastav", cas="07:00") == "Budík sa mi nepodarilo nastaviť."


def test_povel_plati_pre_miestnost_kde_zaznel_inak_pre_prvu():
    d = dom(prof=profil(OBYVACKA, DETSKA))
    povel(d, "Nastav", cas="07:00", preferred_area_id="vzor_detska")
    assert (stav(d, "opakovanie", "detska"), stav(d, "opakovanie")) == ("raz", "vypnutý")
    assert "vás v obývačke zajtra" in povel(d, "Nastav", cas="06:00", preferred_area_id="vzor_kuchyna")
    assert stav(d, "najblizsie") == "2026-01-15 06:00:00"
    assert povel(d, "Kedy", preferred_area_id="vzor_detska").startswith("Budík v detskej izbe zazvoní zajtra o siedmej ráno.")


def test_reproduktor_mimo_profilu_patri_miestnosti_podla_oblasti():
    d = dom(prof=profil(OBYVACKA, "media_player.vzor_radio"),
            stavy={"media_player.vzor_radio": {"stav": "idle", "atributy": {"volume_level": 0.2}, "oblast": "vzor_spalna"}})
    assert "zajtra o šiestej" in povel(d, "Nastav", cas="06:00", preferred_area_id="vzor_spalna")
    assert stav(d, "opakovanie", "r_vzor_radio") == "raz"
    d.cakaj(8 * 3600 + 5)
    assert pustene(d)[0][1] == "media_player.vzor_radio"
    assert povel(d, "Vypni", co="vypni") and d.cakaj(5) is None
    assert hlasitost(d, "media_player.vzor_radio") == 0.2


def test_kedy_a_zrusenie():
    d = dom()
    assert povel(d, "Kedy") == povel(d, "Zrus") == povel(d, "Vypni", co="vypni") == "Budík nie je nastavený."
    povel(d, "Nastav", cas="06:00", opakovanie="každý deň")
    assert povel(d, "Kedy") == "Budík zazvoní zajtra o šiestej ráno. Je na každý deň."
    d.zmen("input_boolean.redimo_domov_dovolenka", "on")
    assert "kým je zapnutá dovolenka, nezvoní" in povel(d, "Kedy")
    assert povel(d, "Vypni", co="vypni") == "Dobre, budík na každý deň o šiestej ráno je zrušený."
    d.cakaj(9 * 3600)
    assert stav(d, "opakovanie") == "vypnutý" and not pustene(d)


@pytest.mark.parametrize("teraz, opak, najblizsie, potom, veta", [
    (VECER, "každý deň", "2026-01-15", "2026-01-16", "Dobre, zajtra vás budiť nebudem. Najbližšie zazvoní v piatok o pol siedmej ráno."),
    (STREDA.replace(day=15, hour=22), "pracovné dni", "2026-01-16", "2026-01-19", "v pondelok"),
    (STREDA.replace(hour=0, minute=30), "každý deň", "2026-01-14", "2026-01-15", "zajtra o pol siedmej"),
    (STREDA.replace(day=16, hour=22), "pracovné dni", "2026-01-19", "2026-01-19", "v pondelok")])
def test_zajtra_ma_nebud_vynecha_len_jeden_den(teraz, opak, najblizsie, potom, veta):
    d = dom(teraz, opakovanie_obyvacka=opak, cas_obyvacka="06:30:00", najblizsie_obyvacka=najblizsie + " 06:30:00")
    assert veta in povel(d, "Vynechaj", den="zajtra")
    assert (stav(d, "najblizsie"), stav(d, "opakovanie")) == (potom + " 06:30:00", opak)


@pytest.mark.parametrize("opak, cas, najblizsie, veta", [
    ("každý deň", "06:00:00", "2026-01-14", "Dobre, dnes ráno vás budiť nebudem. Najbližšie zazvoní zajtra o šiestej ráno."),
    ("raz", "06:00:00", "2026-01-15", "Dobre, dnes ráno vás budiť nebudem. Najbližšie zazvoní zajtra o šiestej ráno."),
    ("raz", "06:00:00", "2026-01-14", "Dobre, budík dnes o šiestej ráno je zrušený."),
    ("každý deň", "21:00:00", "2026-01-14", "Dobre, dnes vás budiť nebudem. Najbližšie zazvoní zajtra o deviatej večer.")])
def test_po_polnoci_povie_den_podla_kalendara(opak, cas, najblizsie, veta):
    d = dom(STREDA.replace(hour=0, minute=30), opakovanie_obyvacka=opak, cas_obyvacka=cas, najblizsie_obyvacka=f"{najblizsie} {cas}")
    assert povel(d, "Vynechaj", den="zajtra") == veta


@pytest.mark.parametrize("opak, veta, potom", [
    ("každý deň", "Dobre, dnes vás budiť nebudem. Najbližšie zazvoní zajtra o pol siedmej ráno.", "každý deň"),
    ("raz", "Budík je vypnutý. Dobré ráno.", "vypnutý")])
def test_dnes_ma_nebud_ukonci_aj_zvonenie(opak, veta, potom):
    d = rano(opak)
    d.cakaj(75)
    assert povel(d, "Vynechaj", den="dnes") == veta and stav(d, "zvoni") == "off"
    d.cakaj(1)
    pocet = len(pustene(d))
    assert d.states(OBYVACKA) == "idle" and hlasitost(d) == 0.3
    assert (stav(d, "opakovanie"), stav(d, "najblizsie")) == (potom, "2026-01-15 06:30:00")
    d.cakaj(3600)
    assert len(pustene(d)) == pocet and udalosti(d) == [{"miestnost": "obyvacka", "kto": "clovek"}]


def test_slovo_ticho_vypne_budik_ktory_prave_zvoni():
    """Kto pri zvonení povie jednotke „ticho“ alebo „stačí“, myslí budík. Inokedy sa tým len skončí rozhovor."""
    d = rano()
    assert d.povedz("RedimoDomovHlasKoniec") == "" and stav(d, "opakovanie") == "každý deň"
    d.cakaj(90)
    assert stav(d, "zvoni") == "on"
    assert d.povedz("RedimoDomovHlasKoniec") and stav(d, "zvoni") == "off"


def test_dnes_ma_nebud_po_polnoci_vynecha_aj_dnesny_vecer():
    d = dom(STREDA.replace(hour=23, minute=49), trvanie=30, opakovanie_obyvacka="každý deň", cas_obyvacka="23:50:00",
            najblizsie_obyvacka="2026-01-14 23:50:00")
    d.cakaj(15 * 60)
    assert stav(d, "zvoni") == "on"
    povel(d, "Vynechaj", den="dnes")
    assert stav(d, "zvoni") == "off" and stav(d, "najblizsie") == "2026-01-16 23:50:00"


def test_dnes_ma_nebud_z_kuchyne_plati_pre_budik_ktory_zvoni():
    d = rano(izba="detska", prof=profil(OBYVACKA, DETSKA), opakovanie_obyvacka="každý deň", cas_obyvacka="08:00:00",
             najblizsie_obyvacka="2026-01-14 08:00:00")
    d.cakaj(70)
    povel(d, "Vynechaj", den="dnes", preferred_area_id="vzor_kuchyna")
    assert stav(d, "zvoni", "detska") == "off" and stav(d, "najblizsie") == "2026-01-14 08:00:00"


def test_vynechany_den_plati_aj_ked_dovtedy_este_zvoni():
    d = rano(teraz=RANO.replace(hour=6, minute=0))
    assert "Najbližšie zazvoní dnes o pol siedmej ráno" in povel(d, "Vynechaj", den="zajtra")
    d.cakaj(31 * 60)
    povel(d, "Vypni", co="vypni")
    assert stav(d, "najblizsie") == "2026-01-16 06:30:00"


def test_vynechanie_zrusi_jednorazovy_budik():
    d = dom(opakovanie_obyvacka="raz", cas_obyvacka="06:30:00", najblizsie_obyvacka="2026-01-15 06:30:00")
    assert "je zrušený" in povel(d, "Vynechaj", den="zajtra") and stav(d, "opakovanie") == "vypnutý"


# --- budenie -----------------------------------------------------------------------------------

def test_zvoni_od_tichej_po_nastavenu_hlasitost_a_po_vypnuti_vsetko_vrati():
    d = rano()
    d.cakaj(59)
    assert not pustene(d)
    d.cakaj(171)                                   # po troch minútach by sa už pridalo ďalšie
    hrane = pustene(d)
    assert hrane[0] == (60.0, OBYVACKA, MELODIA) and {h[1:] for h in hrane} == {(OBYVACKA, MELODIA)} and len(hrane) > 10
    sila = [u["volume_level"] for _, u in d.sluzby_volane("media_player.volume_set")]
    assert sila[0] == 0.08 and sila == sorted(sila) and sila[-1] == 0.4
    assert not napisane(d) and not udalosti(d)
    assert povel(d, "Vypni", co="vypni") == "Budík je vypnutý. Dobré ráno."
    d.cakaj(5)
    assert hlasitost(d) == 0.3 and d.states(OBYVACKA) == "idle" and not predtym(d)
    assert udalosti(d) == [{"miestnost": "obyvacka", "kto": "clovek"}]
    assert stav(d, "najblizsie") == "2026-01-15 06:30:00"
    pocet = len(pustene(d))
    d.cakaj(3600)
    assert len(pustene(d)) == pocet and len(udalosti(d)) == 1


def test_jednorazovy_budik_sa_po_zvoneni_vypne():
    d = rano("raz")
    d.cakaj(70)
    povel(d, "Vypni", co="hore")
    d.cakaj(86400 + 60)
    assert stav(d, "opakovanie") == "vypnutý" and max(t for t, *_ in pustene(d)) <= 70


def test_vypnutie_hned_po_starte_neskor_nic_nespusti():
    d = rano(radio="on", stanica=STANICA)
    d.cakaj(60)                                    # povel na hranie odišiel, reproduktor ešte nehrá
    povel(d, "Vypni", co="vypni")
    d.cakaj(60)
    assert d.states(OBYVACKA) == "idle" and len(pustene(d)) == 1 and hlasitost(d) == 0.3


def test_vypnut_sa_da_aj_z_inej_miestnosti_a_dalsi_budik_ostane():
    d = rano(izba="detska", prof=profil(OBYVACKA, DETSKA), opakovanie_obyvacka="každý deň", cas_obyvacka="08:00:00",
             najblizsie_obyvacka="2026-01-14 08:00:00")
    d.cakaj(70)
    assert "vypnutý" in povel(d, "Zrus", preferred_area_id="vzor_kuchyna")
    d.cakaj(5)
    assert stav(d, "opakovanie", "detska") == "každý deň" and stav(d, "najblizsie", "detska") == "2026-01-15 06:30:00"
    assert stav(d, "najblizsie") == "2026-01-14 08:00:00" and len(udalosti(d)) == 1


def test_odlozeny_budik_zazvoni_znova():
    d = rano("raz")
    d.cakaj(70)
    assert povel(d, "Odloz") == "Dobre, zazvoním znova o desať minút."
    d.cakaj(10)
    assert d.states(OBYVACKA) == "idle" and hlasitost(d) == 0.3 and not udalosti(d)
    assert povel(d, "Kedy") == "Budík zazvoní dnes o šiestej štyridsať ráno."
    pocet = len(pustene(d))
    d.cakaj(9 * 60)
    assert len(pustene(d)) == pocet
    d.cakaj(120)
    assert len(pustene(d)) > pocet
    povel(d, "Vypni", co="vypni")
    d.cakaj(5)
    assert stav(d, "opakovanie") == "vypnutý" and len(udalosti(d)) == 1
    assert povel(d, "Odloz", minuty=5) == "Budík teraz nezvoní, nie je čo odložiť."


def test_novy_cas_pocas_zvonenia_zvonenie_ukonci():
    d = rano("raz")
    d.cakaj(70)
    povel(d, "Nastav", minuty=30)
    d.cakaj(60)
    assert d.states(OBYVACKA) == "idle" and stav(d, "najblizsie") == "2026-01-14 07:00:00" and stav(d, "opakovanie") == "raz"


def test_opakovany_budik_nezmizne_pre_jedno_ine_rano():
    d = rano()
    d.cakaj(70)
    assert povel(d, "Nastav", minuty=30) == "Dobre, zobudím vás dnes o siedmej ráno."
    d.cakaj(60)
    assert d.states(OBYVACKA) == "idle" and not udalosti(d)
    assert (stav(d, "opakovanie"), stav(d, "najblizsie")) == ("každý deň", "2026-01-15 06:30:00")
    assert (stav(d, "opakovanie", "obyvacka_druhy"), stav(d, "najblizsie", "obyvacka_druhy")) == ("raz", "2026-01-14 07:00:00")


def test_kto_vstane_skor_toho_uz_nebudi():
    d = rano(teraz=RANO.replace(minute=0))
    assert povel(d, "Vypni", co="hore") == "Dobre, dnes o pol siedmej ráno už budiť nebudem. Ďalší budík je zajtra o pol siedmej ráno."
    d.cakaj(3600)
    assert not pustene(d) and stav(d, "opakovanie") == "každý deň"
    assert povel(d, "Vypni", co="hore") == "Dobre. Budík ostáva, zazvoní zajtra o pol siedmej ráno."


@pytest.mark.parametrize("hodina, miestny", [(6, True), (4, False)])
def test_sam_prestane_a_povie_to(hodina, miestny):
    d = dom(STREDA.replace(hour=hodina, minute=59), trvanie=5, opakovanie_obyvacka="raz", cas_obyvacka=f"0{hodina + 1}:00:00",
            najblizsie_obyvacka=f"2026-01-14 0{hodina + 1}:00:00")
    d.cakaj(60 + 5 * 60 + 30)
    assert udalosti(d) == [{"miestnost": "obyvacka", "kto": "sam"}] and hlasitost(d) == 0.3
    veta = "Budík v obývačke zvonil päť minút, preto som ho vypla."
    assert (veta in [u.get("message") for _, u in d.sluzby_volane("assist_satellite.announce")]) is miestny
    assert (napisane(d)[1:] == [veta]) is not miestny                # v noci to len napíše; prvá správa je, že nikto nevypol
    assert pustene(d)[-1][0] < 60 + 5 * 60


def test_nikdy_nezvoni_dlhsie_nez_pol_hodiny():
    d = rano(trvanie=500)
    d.cakaj(32 * 60)
    assert stav(d, "zvoni") == "off" and len(udalosti(d)) == 1


def test_vypnuty_reproduktor_najprv_zapne_aby_poznal_hlasitost():
    d = rano(stavy={OBYVACKA: "off"})
    d.cakaj(80)
    povel(d, "Vypni", co="vypni")
    d.cakaj(5)
    assert hlasitost(d) == 0.55


@pytest.mark.parametrize("pozna, potom", [(True, 0.3), (False, 0.4)])
def test_vypnuty_prehravac_ktory_hlasitost_nehlasi(pozna, potom):
    d = rano(zvuk=Zvuk(hlasi=False))
    if pozna:
        d.zmen(OBYVACKA, "playing")                # večer hral a hlásil 0.3
    d.stavy[OBYVACKA] = d._stav("off")             # vypnutý prehrávač nemá v Home Assistante žiadnu hlasitosť
    d.cakaj(200)
    assert hlasitost(d) == 0.4 and d.stavy[PREDTYM]["atributy"]["videne"].get(OBYVACKA) == ([0.3, False] if pozna else None)
    povel(d, "Vypni", co="vypni")
    d.cakaj(5)
    assert hlasitost(d) == potom and not predtym(d)


def test_stiseny_reproduktor_po_budiku_znova_stisi():
    d = rano(stavy={OBYVACKA: {"stav": "idle", "atributy": {"volume_level": 0.3, "is_volume_muted": True}}})
    d.cakaj(70)
    assert d.stavy[OBYVACKA]["atributy"]["is_volume_muted"] is False
    povel(d, "Vypni", co="vypni")
    d.cakaj(5)
    assert d.stavy[OBYVACKA]["atributy"]["is_volume_muted"] is True and hlasitost(d) == 0.3


def test_spolocny_reproduktor_dvoch_budikov_dostane_svoju_hlasitost():
    d = rano(prof=profil(OBYVACKA, DETSKA), opakovanie_detska="každý deň", cas_detska="06:32:00",
             najblizsie_detska="2026-01-14 06:32:00", stavy={OBYVACKA: "unavailable", "assist_satellite.vzor_obyvacka": "unavailable"})
    d.cakaj(200)                                   # v detskej najprv budí obývačka, potom vlastný budík
    assert predtym(d) == predtym(d, "detska") == {DETSKA: [0.3, False]}
    for oblast in ("vzor_obyvacka", "vzor_detska"):
        povel(d, "Vypni", co="vypni", preferred_area_id=oblast)
        d.cakaj(5)
    assert hlasitost(d, DETSKA) == 0.3


def test_hudba_z_vecera_sa_nerata_za_zvonenie():
    d = rano(zvuk=Zvuk(nemy=[OBYVACKA]), stavy={OBYVACKA: {"stav": "playing", "atributy": {"volume_level": 0.3}}})
    d.cakaj(90)
    assert len(napisane(d)) == 1


# --- rádio a náhrady ---------------------------------------------------------------------------

def test_radio_hra_a_len_zosilnie():
    d = rano(radio="on", stanica=STANICA)
    d.cakaj(230)
    assert pustene(d) == [(60.0, OBYVACKA, STANICA)] and hlasitost(d) == 0.4
    povel(d, "Vypni", co="vypni")
    d.cakaj(5)
    assert d.states(OBYVACKA) == "idle"


def test_ked_radio_do_10_sekund_nehra_hra_melodia():
    d = rano(zvuk=Zvuk(radio=False), radio="on", stanica=STANICA)
    d.cakaj(120)
    assert pustene(d)[:2] == [(60.0, OBYVACKA, STANICA), (70.0, OBYVACKA, MELODIA)] and not napisane(d)
    assert {u for *_, u in pustene(d)[1:]} == {MELODIA}


@pytest.mark.parametrize("stanica", ["unknown", "", "dajaké rádio"])
def test_radio_bez_adresy_je_melodia(stanica):
    d = rano(radio="on", stanica=stanica)
    d.cakaj(65)
    assert pustene(d)[0] == (60.0, OBYVACKA, MELODIA)


def test_ked_reproduktor_mlci_zvoni_hlasova_jednotka_a_pride_sprava():
    d = rano(satelit=True, stavy={OBYVACKA: "unavailable"})
    d.cakaj(180)
    assert {e for _, e, _ in pustene(d)} == {SATELIT} and pustene(d)[0][0] == 60.0 and not povedane(d)
    assert napisane(d) == ["Je pol siedmej, čas vstávať. Budík v obývačke na svojom reproduktore nehrá, skúšam zobudiť inak."]
    povel(d, "Vypni", co="vypni")
    d.cakaj(5)
    assert hlasitost(d, SATELIT) == 0.6


def test_jednotka_bez_prehravaca_budi_hlasom_aj_v_noci_a_v_tichu():
    d = dom(STREDA.replace(hour=4, minute=59), opakovanie_obyvacka="raz", cas_obyvacka="05:00:00",
            najblizsie_obyvacka="2026-01-14 05:00:00", stavy={OBYVACKA: "unavailable"})
    d.zmen("input_boolean.redimo_domov_ticho", "on")
    d.cakaj(180)
    assert len(povedane(d)) >= 4 and not pustene(d) and len(napisane(d)) == 1
    povel(d, "Vypni", co="vypni")
    pocet = len(povedane(d))
    d.cakaj(300)
    assert len(povedane(d)) == pocet


def test_bez_suboru_s_melodiou_zobudi_hlasom():
    d = rano(zvuk=Zvuk(subor=False))
    d.cakaj(120)
    assert povedane(d) and len(napisane(d)) == 1


def test_hlas_z_reproduktora_silnie_a_nevypocute_vety_nezahltia_telefon():
    zvuk = Zvuk(subor=False)
    d = rano(zvuk=zvuk, stavy={"assist_satellite.vzor_obyvacka": "unavailable", KUCHYNA: "unavailable", DETSKA: "unavailable"})
    d.cakaj(200)
    assert hlasitost(d) == 0.4 and len(napisane(d)) == 1
    zvuk.rec = False                                # odteraz nezaznie ani veta
    d.cakaj(12 * 60)
    assert 2 <= len(napisane(d)) <= 8


def test_ked_v_izbe_nic_nejde_zvoni_iny_reproduktor():
    d = rano(stavy={OBYVACKA: "unavailable", "assist_satellite.vzor_obyvacka": "unavailable"})
    d.cakaj(120)
    assert {e for _, e, _ in pustene(d)} == {KUCHYNA} and len(napisane(d)) == 1
    povel(d, "Vypni", co="vypni")
    d.cakaj(5)
    assert hlasitost(d, KUCHYNA) == 0.3


RADIO = "media_player.vzor_radio"


@pytest.mark.parametrize("reproduktory, stavy", [
    ((OBYVACKA,), {}),
    # Reproduktor mimo profilu patrí miestnosti podľa oblasti.
    ((OBYVACKA, RADIO), {KUCHYNA: "unavailable", DETSKA: "unavailable", RADIO: {"stav": "idle", "oblast": "vzor_kuchyna"}})])
def test_bez_melodie_aj_hlavneho_reproduktora_zobudi_zaloha_hlasom(reproduktory, stavy):
    d = rano(zvuk=Zvuk(subor=False), prof=profil(*reproduktory),
             stavy={OBYVACKA: "unavailable", "assist_satellite.vzor_obyvacka": "unavailable", **stavy})
    d.cakaj(150)
    assert hovorili(d) == {"assist_satellite.vzor_kuchyna"} and len(povedane(d)) > 2 and len(napisane(d)) == 1


@pytest.mark.parametrize("trvanie, kedy", [(15, 180), (4, 120)])
def test_ked_budik_nikto_nevypne_prida_hlas_a_po_jednom_dalsie(trvanie, kedy):
    d = rano(trvanie=trvanie)
    d.cakaj(60 + kedy - 5)
    assert {e for _, e, _ in pustene(d)} == {OBYVACKA} and not napisane(d) and not povedane(d)
    d.cakaj(15)
    assert napisane(d) == ["Budík v obývačke ešte nikto nevypol. Možno ho nepočuť, skúšam zobudiť aj inak."]
    assert hovorili(d) == {"assist_satellite.vzor_obyvacka"} and {e for _, e, _ in pustene(d)} == {OBYVACKA, KUCHYNA}
    d.cakaj(40)
    assert {e for t, e, _ in pustene(d) if t > 60 + kedy + 20} == {OBYVACKA, KUCHYNA, DETSKA}, "hlavný hrá ďalej"
    povel(d, "Vypni", co="vypni")
    d.cakaj(5)
    pocet = len(pustene(d)), len(povedane(d))
    assert [(hlasitost(d, e), d.states(e)) for e in (OBYVACKA, KUCHYNA, DETSKA)] == [(0.3, "idle")] * 3
    d.cakaj(600)
    assert (len(pustene(d)), len(povedane(d))) == pocet and len(napisane(d)) == 1


def test_pridany_reproduktor_bez_melodie_skusi_hlas():
    d = rano(zvuk=Zvuk(subor=False), radio="on", stanica=STANICA)
    d.cakaj(60 + 180 + 60)
    assert hovorili(d) == {f"assist_satellite.vzor_{x}" for x in ("obyvacka", "kuchyna", "detska")}


def test_pridavanie_nesiaha_na_reproduktor_ktory_zvoni_sam():
    d = rano(prof=profil(OBYVACKA, DETSKA), opakovanie_detska="každý deň", cas_detska="06:30:00", najblizsie_detska="2026-01-14 06:30:00")
    d.cakaj(60 + 180 + 60)
    assert set(predtym(d)) == {OBYVACKA, KUCHYNA} and set(predtym(d, "detska")) == {DETSKA, KUCHYNA}


def test_vypadok_hlavneho_nespusti_melodiu_na_pridanom_dvakrat():
    d = rano(stavy={"assist_satellite.vzor_obyvacka": "unavailable", DETSKA: "unavailable"})
    d.cakaj(60 + 180 + 30)
    d.zmen(OBYVACKA, "unavailable")
    d.cakaj(120)
    casy = [t for t, e, _ in pustene(d) if e == KUCHYNA]
    assert casy[-1] > 370 and min(b - a for a, b in zip(casy, casy[1:])) > 5


def test_vypadok_pocas_zvonenia_a_navrat():
    d = rano(stavy={"assist_satellite.vzor_obyvacka": "unavailable", KUCHYNA: "unavailable", DETSKA: "unavailable"})
    d.cakaj(75)
    d.zmen(OBYVACKA, "unavailable")
    d.cakaj(60)
    assert len(napisane(d)) == 1
    pocet = len(pustene(d))
    d.zmen(OBYVACKA, "idle")
    d.cakaj(60)
    assert len(pustene(d)) > pocet and len(napisane(d)) == 1


def test_nahradny_reproduktor_s_vlastnym_budikom_sa_neberie():
    d = rano(prof=profil(OBYVACKA, DETSKA), opakovanie_detska="každý deň", cas_detska="06:30:00",
             najblizsie_detska="2026-01-14 06:30:00", stavy={OBYVACKA: "unavailable", "assist_satellite.vzor_obyvacka": "unavailable"})
    d.cakaj(120)
    povel(d, "Vypni", co="vypni", preferred_area_id="vzor_detska")
    d.cakaj(5)
    assert hlasitost(d, DETSKA) == 0.3 and KUCHYNA in {e for _, e, _ in pustene(d)}


@pytest.mark.parametrize("dom_", ["cely", "bez_hlavneho", "jediny_reproduktor"])
def test_zobudi_a_da_sa_vypnut_aj_ked_hociktory_povel_skonci_chybou(dom_):
    """Svetlo aj zvuk prídu načas a po vypnutí nikde nič nehrá, nech nečakanou chybou skončí ktorýkoľvek z povelov."""
    prof = profil(svetla=(LAMPA,))
    if dom_ == "jediny_reproduktor":
        prof = uprav(prof, miestnosti=tuple(uprav(m, satelit=None, reproduktor=OBYVACKA if m.id == "obyvacka" else None)
                                            for m in prof.miestnosti))
    stisena = {"stav": "idle", "atributy": {"volume_level": 0.3, "is_volume_muted": True}}

    def dej():
        d = rano(teraz=RANO.replace(minute=24), svitanie=5, prof=prof, stavy={
            LAMPA: "off", OBYVACKA: "unavailable" if dom_ == "bez_hlavneho" else stisena})
        d.cakaj(6 * 60 + 50)
        d.hralo = [e for _, e, _ in pustene(d)] + [*hovorili(d)] + d.sluzby_volane("tts.speak")
        d.cakaj(200)                                        # nikto nevypol, pridali sa ďalšie
        d.odpoved = povel(d, "Vypni", co="vypni")
        d.cakaj(15)
        return d

    def slub(d, povel_):
        komu = (povel_ or ("", None))[1]
        assert d.hralo, "nikto nezobudil"
        assert jas(d) == 255 or komu == LAMPA, "svetlo nesvieti"
        assert d.odpoved.startswith("Budík je vypnutý."), d.odpoved
        assert len(udalosti(d)) == 1 and not predtym(d), "ostalo napoly"
        repro = [e for e in (OBYVACKA, KUCHYNA, DETSKA) if e in d.stavy and d.states(e) != "unavailable" and e != komu]
        assert not [(e, d.states(e), hlasitost(d, e)) for e in repro if d.states(e) == "playing" or hlasitost(d, e) != 0.3]
        assert OBYVACKA not in repro or d.stavy[OBYVACKA]["atributy"]["is_volume_muted"], "stíšenie sa nevrátilo"
    p.kazdy_povel(dej, slub)


# --- vypnutie, kým sa niečo ešte len pripravuje ------------------------------------------------

class Pomaly(Zvuk):
    """Hlas aj melódia sa pripravujú tri sekundy a služba na to čaká. Povel, ktorý medzitým prišiel, reproduktor už neplatí."""
    priprava = 3

    def _o_chvilu(self, dom, e, dlho, **atributy):
        def zacni():
            self.beh[e] = beh = self.beh.get(e, 0) + 1
            dom._zmen(e, "playing", atributy)
            dom.naplanuj(dlho, lambda: self.beh[e] == beh and dom._zmen(e, "idle"))
        dom.naplanuj(self.priprava, zacni)
        return p.Trva(self.priprava)

    def hraj(self, dom, e, data):
        return self._o_chvilu(dom, e, 9)

    def vyslov(self, dom, e, data):
        return self._o_chvilu(dom, data["media_player_entity_id"], 4)


def bez_jednotky(*reproduktory):
    """Obývačka nemá hlasovú jednotku, hovorí v nej reproduktor."""
    d = profil(*reproduktory)
    return uprav(d, miestnosti=tuple(uprav(m, satelit=None) if m.id == "obyvacka" else m for m in d.miestnosti))


def pockaj_na(d, *sluzby, najviac=400):
    """Posúva čas po sekunde, kým neodíde niektorá z týchto služieb."""
    n = len(d.volania)
    for _ in range(najviac):
        if any(s in sluzby for _, s, _ in d.volania[n:]):
            return
        d.cakaj(1)
    raise AssertionError(f"{sluzby} neprišli")


def ticho_a_povodna_hlasitost(d, kolko, *reproduktory):
    """Od tejto chvíle sa po dvoch sekundách už nič neozve a hlasitosť je tá spred budíka."""
    d.cakaj(5)
    for _ in range(kolko):
        d.cakaj(1)
        assert [(e, d.states(e), hlasitost(d, e)) for e in reproduktory] == [(e, "idle", 0.3) for e in reproduktory]


VYPNUTIA = [("Vynechaj", {"den": "dnes"}, "Budík je vypnutý."), ("Vypni", {"co": "vypni"}, "Budík je vypnutý."),
            ("Odloz", {"minuty": 2}, "Dobre, zazvoním znova o dve minúty.")]


@pytest.mark.parametrize("zamer, sloty, veta", VYPNUTIA, ids=["dnes_nebud", "vypni", "odloz"])
@pytest.mark.parametrize("co", ["tts.speak", "media_player.play_media"], ids=["hlas", "druhy_reproduktor"])
def test_co_sa_pri_vypnuti_este_len_pripravuje_uz_nezaznie(co, zamer, sloty, veta):
    """Po minúte bez vypnutia sa pridal hlas a druhý reproduktor. Budík sa vypne presne medzi prípravou a prehratím."""
    d = rano("raz", prof=bez_jednotky(), zvuk=Pomaly(), trvanie=2, stavy={"assist_satellite.vzor_kuchyna": "unavailable"})
    d.cakaj(60 + 59)
    assert d.states(OBYVACKA) == "playing" and not povedane(d) and not d.sluzby_volane("tts.speak")
    pockaj_na(d, "tts.speak")
    if co == "media_player.play_media" and KUCHYNA not in {e for _, e, _ in pustene(d)}:
        pockaj_na(d, co)
    odpoved = povel(d, zamer, **sloty)
    assert odpoved.startswith(veta), odpoved
    ticho_a_povodna_hlasitost(d, 60, OBYVACKA, KUCHYNA)
    assert not predtym(d) and not napisane(d)[1:], "vetu, ktorú nikto nepočul, po vypnutí už nepíše"
    d.cakaj(120)
    assert (d.states(entita("zvoni_obyvacka")) == "on") is (zamer == "Odloz")


def test_hlas_ktory_caka_na_koniec_rozhovoru_po_vypnuti_uz_nezaznie():
    """Človek budík vypína práve cez jednotku, na ktorú čaká aj veta „čas vstávať“."""
    jednotka = "assist_satellite.vzor_obyvacka"
    d = rano(trvanie=2)
    d.cakaj(60 + 58)
    d.zmen(jednotka, "listening")
    d.cakaj(6)
    assert d.states("script.redimo_domov_povedz") == "on" and not povedane(d)
    d.zmen(jednotka, "processing")
    povel(d, "Vypni", co="vypni")
    d.zmen(jednotka, "responding")
    d.cakaj(3)
    d.zmen(jednotka, "idle")
    d.cakaj(120)
    vety = [unquote(str(u)) for _, u in d.sluzby_volane("assist_satellite.announce")]
    assert not [v for v in vety if "vstávať" in v] and d.states("script.redimo_domov_povedz") == "off"


def test_ranny_prehlad_po_vypnuti_budika_dopovie():
    """Zastavenie oneskoreného hlasu nesmie zobrať hlásenie, ktoré po budíku prišlo na ten istý reproduktor."""
    d = rano("raz", prof=bez_jednotky(), zvuk=Pomaly(), trvanie=2)
    d.cakaj(60 + 59)
    pockaj_na(d, "tts.speak")
    povel(d, "Vypni", co="vypni")
    d._skript("script.redimo_domov_povedz", {"text": "Dobré ráno, vonku je jasno.", "miestnost": "obyvacka"})
    hralo = 0
    for _ in range(40):
        d.cakaj(1)
        hralo += d.states(OBYVACKA) == "playing"
    assert [u["message"] for _, u in d.sluzby_volane("tts.speak")][-1].startswith("Dobré ráno") and hralo == 4


class Dlhy(Zvuk):
    """Veta trvá pol minúty a melódia chýba. Jednotku preruší len iný zvuk, povel stop by jej zastavil hudbu pod hlásením."""

    def __init__(self):
        super().__init__(subor=False)
        self.znie = {}

    def _rec(self, dom, e, ako, text, dlho=30):
        self.beh[e] = beh = self.beh.get(e, 0) + 1
        self.znie[e] = text
        dom._zmen(e, ako)

        def koniec():
            if self.beh[e] == beh:
                self.znie.pop(e)
                dom._zmen(e, "idle")
        dom.naplanuj(dlho, koniec)

    def povedz(self, dom, e, data):
        if dom.states(e) == "responding":
            raise p.ChybaSluzby("jednotka ešte hovorí")
        self._rec(dom, e, "responding", unquote(data.get("message") or data["media_id"]))

    def vyslov(self, dom, e, data):
        self._rec(dom, data["media_player_entity_id"], "playing", data["message"])

    def hraj(self, dom, e, data):
        if data.get("announce"):
            self._rec(dom, "assist_satellite.vzor_obyvacka", "responding", "tón", 1)

    def ticho(self, dom, e, data):
        super().ticho(dom, e, data)
        self.znie.pop(e, None)


@pytest.mark.parametrize("hned", [True, False], ids=["prehlad_hned", "prehlad_neskor"])
@pytest.mark.parametrize("kde", ["assist_satellite.vzor_obyvacka", OBYVACKA], ids=["jednotka", "reproduktor"])
def test_veta_ktora_uz_znie_po_vypnuti_budika_nedohovori(kde, hned):
    """Zvonenie niekto vypne uprostred vety. Do troch sekúnd stíchne a ranný prehľad potom zaznie celý."""
    zvuk, izba = Dlhy(), "obyvacka"
    if kde == OBYVACKA:                                     # budík hrá na rádiu, vetu povie druhý reproduktor izby
        izba, prof = "r_vzor_radio", bez_jednotky(RADIO)
        stavy = {RADIO: {"stav": "idle", "oblast": "vzor_obyvacka", "atributy": {"volume_level": 0.3}}}
    else:
        prof, stavy = None, {SATELIT: {"stav": "idle", "zariadenie": "z_obyvacka",
                                       "atributy": {"volume_level": 0.6, "supported_features": 1048576 | 4096}}}
    d = rano("raz", izba=izba, prof=prof, zvuk=zvuk, stavy=stavy)
    pockaj_na(d, "tts.speak", "assist_satellite.announce")
    d.cakaj(4)
    assert "vstávať" in zvuk.znie[kde]
    d.zmen(entita(f"zvoni_{izba}"), "off")
    znelo = []
    for s in range(70):
        if s == (0 if hned else 5):
            d._skript("script.redimo_domov_povedz", {"text": "Dobré ráno, vonku je jasno.", "miestnost": "obyvacka"})
        d.cakaj(1)
        znelo.append(zvuk.znie.get(kde, ""))
    assert not [s for s, z in enumerate(znelo) if "vstávať" in z and s >= 3], "veta hovorí ďalej"
    assert sum("Dobré ráno" in z for z in znelo) >= 29 and not zvuk.znie and not napisane(d)[1:], (znelo, napisane(d))


def test_oneskorena_hlasitost_neostane_po_budiku():
    """Prehrávač nastaví hlasitosť až o dve sekundy. Povel budíka tak dobehne po tom, ktorý vracia pôvodnú."""
    class Hlasitost(Zvuk):
        def hlasitost(self, dom, e, data):
            if data["volume_level"] == 0.3:                 # pôvodnú vracia hneď
                return super().hlasitost(dom, e, data)
            dom.naplanuj(2, lambda: Zvuk.hlasitost(self, dom, e, data))
            return p.Trva(2)
    d = rano("raz", zvuk=Hlasitost())
    pockaj_na(d, "media_player.volume_set")
    povel(d, "Vypni", co="vypni")
    d.cakaj(15)
    assert hlasitost(d) == 0.3 and not predtym(d) and d.states(OBYVACKA) == "idle"


class Zaseknuty(Dlhy):
    """Prehrávač, ktorý chvíľu neprijíma povely. Buď ich vykoná v poradí, až keď sa uvoľní, alebo ich odmietne."""

    def __init__(self, ako="caka"):
        super().__init__()
        self.subor, self.ako, self.volny, self.meni = True, ako, {}, []

    def zasekni(self, d, sekund, *reproduktory):
        self.volny.update({e: d.teraz + timedelta(seconds=sekund) for e in reproduktory})

    def _rec(self, dom, e, ako, text, dlho=12):
        super()._rec(dom, e, ako, text, dlho)

    def _az(self, dom, e, urob):
        ostava = (self.volny.get(e, dom.teraz) - dom.teraz).total_seconds()
        if ostava <= 0:
            return urob()
        if self.ako == "odmieta":
            raise p.ChybaSluzby("prehrávač neodpovedá")
        dom.naplanuj(ostava, urob)
        return p.Trva(ostava)

    def hlasitost(self, dom, e, data):
        self.meni.append((e, data["volume_level"], (dom.teraz - dom.zaciatok).total_seconds()))
        return self._az(dom, e, lambda: Zvuk.hlasitost(self, dom, e, data))

    def ticho(self, dom, e, data):
        return self._az(dom, e, lambda: Dlhy.ticho(self, dom, e, data))

    def hraj(self, dom, e, data):
        return self._az(dom, e, lambda: Zvuk.hraj(self, dom, e, data))

    def vyslov(self, dom, e, data):
        return self._az(dom, data["media_player_entity_id"], lambda: Dlhy.vyslov(self, dom, e, data))

    def sluzby(self):
        return {**super().sluzby(), "media_player.media_pause": self.ticho, "media_player.turn_off": self.ticho}


def zaseknuty_budik(ako="caka", sekund=40, opak="každý deň", **k):
    """Obývačka bez jednotky, jej reproduktor budí a pred vypnutím prestane prijímať povely. Iný reproduktor v dome nie je."""
    zvuk = Zaseknuty(ako)
    d = rano(opak, prof=bez_jednotky(), zvuk=zvuk, stavy={KUCHYNA: "unavailable", DETSKA: "unavailable"}, **k)
    d.cakaj(200)
    zvuk.zasekni(d, sekund, OBYVACKA)
    return d, zvuk


def vracia(d):
    """Reproduktory, na ktorých sa pôvodná hlasitosť ešte nevrátila."""
    return d.stavy[PREDTYM]["atributy"].get("vracia")


AKO = pytest.mark.parametrize("ako", ["caka", "odmieta"])


@AKO
def test_hlasitost_sa_vrati_aj_na_prehravaci_ktory_40_sekund_neprijima_povely(ako):
    """Druhý reproduktor pribudol a budík hovorí. Človek ho vypne o päť sekúnd, prehrávače poslúchnu až o štyridsať."""
    zvuk = Zaseknuty(ako)
    pred = {OBYVACKA: 0.33, KUCHYNA: 0.5}
    d = rano("raz", prof=bez_jednotky(), zvuk=zvuk, hlasitost=35, stavy={DETSKA: "unavailable", **{
        e: {"stav": "idle", "atributy": {"volume_level": h}} for e, h in pred.items()}})
    d.cakaj(200)
    pockaj_na(d, "tts.speak")
    d.cakaj(5)
    assert "vstávať" in zvuk.znie[OBYVACKA] and hlasitost(d) == 0.35
    zvuk.zasekni(d, 40, OBYVACKA, KUCHYNA)
    zvuk.meni.clear()
    zaciatok = d.teraz
    assert povel(d, "Vynechaj", den="dnes").startswith("Budík je vypnutý.")
    assert d.teraz == zaciatok, "odpoveď čakala na prehrávač"
    d.cakaj(12)
    assert len(udalosti(d)) == 1 and d.states(f"script.{B}ukonci") == "off", "ostatné moduly čakali na prehrávač"
    d.cakaj(38)
    assert {e: hlasitost(d, e) for e in pred} == pred and not predtym(d) and not vracia(d)
    assert not zvuk.znie and d.states(OBYVACKA) == d.states(KUCHYNA) == "idle"
    assert ako == "odmieta" or len(zvuk.meni) == 2, "do prehrávača, ktorý ešte neposlúchol, išiel druhý povel"
    pocet = len(zvuk.meni), len(d.sluzby_volane("tts.speak"))
    d.cakaj(600)
    assert (len(zvuk.meni), len(d.sluzby_volane("tts.speak"))) == pocet


@AKO
@pytest.mark.parametrize("kedy", [10, 60])
def test_hlasitost_ktoru_medzitym_zmenil_clovek_ostane(ako, kedy):
    d, zvuk = zaseknuty_budik(ako, 80)
    povel(d, "Vypni", co="vypni")
    d.cakaj(kedy)
    d.zmen(OBYVACKA, d.states(OBYVACKA), volume_level=0.2)       # gombíkom na reproduktore
    d.cakaj(90 - kedy)
    assert hlasitost(d) == 0.2 and not vracia(d)
    d.cakaj(600)
    assert hlasitost(d) == 0.2 and d.stavy[PREDTYM]["atributy"]["videne"][OBYVACKA] == [0.2, False]


@AKO
def test_poplach_pocas_vracania_zaznie_cely_a_nestisi_sa(ako):
    d, zvuk = zaseknuty_budik(ako, 20)
    povel(d, "Vypni", co="vypni")
    d.cakaj(18)
    d._skript("script.redimo_domov_povedz", {"text": "Pozor, dym v kuchyni.", "miestnost": "dom", "naliehave": True})
    sila = []
    for _ in range(60):
        d.cakaj(1)
        if "dym" in zvuk.znie.get(OBYVACKA, ""):
            sila.append(hlasitost(d))
    assert len(sila) >= 11 and len(set(sila)) == 1, "poplach nezaznel celý alebo sa počas reči stíšil"
    assert hlasitost(d) == 0.3 and not vracia(d)


def test_neskory_povel_neprepise_hlasitost_ktoru_si_clovek_zvolil_uz_davno():
    """Prehrávač drží starý povel vyše dvoch minút. Medzitým prešla aj minútová kontrola hlasitostí a na voľbu človeka nezabudla."""
    d, zvuk = zaseknuty_budik("caka", 150)
    povel(d, "Vypni", co="vypni")
    d.cakaj(10)
    d.zmen(OBYVACKA, d.states(OBYVACKA), volume_level=0.2)
    d.cakaj(200)
    assert hlasitost(d) == 0.2 and not vracia(d)


def test_hlasitost_zmenenu_tesne_pred_vypnutim_dom_necha():
    """Človek si pri zvonení stíši reproduktor gombíkom a hneď nato budík vypne. Pôvodnú hlasitosť už nechce."""
    zvuk = Zaseknuty()
    d = rano(prof=bez_jednotky(), zvuk=zvuk, stavy={KUCHYNA: "unavailable", DETSKA: "unavailable"})
    d.cakaj(200)
    d.zmen(OBYVACKA, d.states(OBYVACKA), volume_level=0.15)
    zvuk.meni.clear()
    povel(d, "Vypni", co="vypni")
    d.cakaj(60)
    assert hlasitost(d) == 0.15 and not vracia(d) and zvuk.meni == []


@pytest.mark.parametrize("miestnost, naliehave", [("dom", True), ("obyvacka", False)], ids=["poplach", "hlasenie"])
def test_vypnutie_budika_nezrusi_ine_hlasenie_na_tom_istom_reproduktore(miestnost, naliehave):
    zvuk = Zaseknuty()
    d = rano(prof=bez_jednotky(), zvuk=zvuk, stavy={KUCHYNA: "unavailable", DETSKA: "unavailable"})
    d.zmen("input_datetime.redimo_domov_noc_do", "05:00:00")
    d.cakaj(100)
    d._skript("script.redimo_domov_povedz", {"text": "Pozor, tečie voda.", "miestnost": miestnost, "naliehave": naliehave})
    pockaj_na(d, "tts.speak")
    d.cakaj(5)
    povel(d, "Vypni", co="vypni")
    znelo = 0
    for _ in range(50):
        znelo += "voda" in zvuk.znie.get(OBYVACKA, "")
        d.cakaj(1)
    assert znelo >= 6 and hlasitost(d) == 0.3 and d.states(OBYVACKA) == "idle" and not vracia(d)


def test_novy_budik_pocas_vracania_nezabudne_povodnu_hlasitost():
    d, zvuk = zaseknuty_budik("odmieta", 100, "raz")
    povel(d, "Odloz", minuty=2)
    d.cakaj(60)
    assert hlasitost(d) == 0.4 and vracia(d)
    zvuk.zasekni(d, 75, OBYVACKA)
    d.cakaj(70)
    assert stav(d, "zvoni") == "on" and predtym(d) == {OBYVACKA: [0.3, False]} and not vracia(d)
    d.cakaj(30)
    assert hlasitost(d) not in (0.3, 0.4), "nový budík si nenastavil svoju hlasitosť"
    povel(d, "Vypni", co="vypni")
    d.cakaj(5)
    assert hlasitost(d) == 0.3 and not vracia(d)


@pytest.mark.parametrize("kto", ["modul", "clovek", "bez_obsahu"])
def test_hudba_vracanie_ukonci_a_povodna_hlasitost_sa_nestrati(kto):
    d, zvuk = zaseknuty_budik("odmieta", 30)
    povel(d, "Vypni", co="vypni")
    d.cakaj(20)
    if kto == "modul":
        zaznam = dict(stav="hra", od=int(d.teraz.timestamp()))
        d.zmen("sensor.redimo_domov_hudba_stav", "x", prehravace=dict([(OBYVACKA, zaznam)]))
    obsah = dict(media_content_id="https://example.com/piesen.mp3") if kto == "clovek" else dict()
    pocet = len(zvuk.meni)
    d.zmen(OBYVACKA, "playing", **obsah)
    d.cakaj(400)
    assert len(zvuk.meni) == pocet and hlasitost(d) == 0.4 and d.states(OBYVACKA) == "playing", "vracanie zasiahlo do hudby"
    d.zmen(OBYVACKA, "idle", media_content_id=None)
    d.cakaj(86400 - 550)
    assert stav(d, "zvoni") == "on" and predtym(d) == {OBYVACKA: [0.3, False]}
    povel(d, "Vypni", co="vypni")
    d.cakaj(5)
    assert hlasitost(d) == 0.3


def test_vracanie_hlasitosti_pokracuje_po_restarte():
    d, zvuk = zaseknuty_budik("odmieta", 60)
    povel(d, "Vypni", co="vypni")
    d.cakaj(15)
    for b in list(d._behy):                                 # reštart všetky bežiace skripty zahodí
        d._ukonci(b["meno"])
    d.zmen(OBYVACKA, "unavailable")
    d.cakaj(10)
    restart(d)
    d.cakaj(20)
    d.zmen(OBYVACKA, "idle")
    d.cakaj(30)
    assert hlasitost(d) == 0.3 and not vracia(d)


@pytest.mark.parametrize("clovek", [False, True])
def test_vracanie_po_piatich_minutach_skonci_a_dalsi_budik_povodnu_hlasitost_pozna(clovek):
    d, zvuk = zaseknuty_budik("odmieta", 1000)
    povel(d, "Vypni", co="vypni")
    koniec = (d.teraz - d.zaciatok).total_seconds() + 300
    d.cakaj(1000)
    assert koniec - 20 < max(t for _, _, t in zvuk.meni) <= koniec and hlasitost(d) == 0.4
    assert d.states(f"script.{B}vracaj") == "off"
    if clovek:
        d.zmen(OBYVACKA, "playing", volume_level=0.25)
        d.zmen(OBYVACKA, "idle")
        assert not vracia(d)
    d.cakaj(86400 - 1100)
    assert predtym(d) == {OBYVACKA: [0.25 if clovek else 0.3, False]}


def test_radio_ktore_stop_odmietlo_nakoniec_stichne():
    zvuk = Zaseknuty("odmieta")
    d = rano(zvuk=zvuk, radio="on", stanica=STANICA)
    d.cakaj(90)
    zvuk.zasekni(d, 40, OBYVACKA)
    povel(d, "Vypni", co="vypni")
    d.cakaj(30)
    assert d.states(OBYVACKA) == "playing"
    d.cakaj(25)
    assert d.states(OBYVACKA) == "idle" and hlasitost(d) == 0.3 and not vracia(d)


def test_budik_pocka_na_hlasenie_ale_najviac_minutu():
    """Práve môže znieť poplach. Melódia ho nepretne, budenie sa tým však nestratí."""
    d = rano("raz")

    def dlho(dom, e, data):
        dom._zmen(e, "responding")
        dom.naplanuj(35, lambda: dom._zmen(e, "idle"))
    d.sluzby["assist_satellite.announce"] = dlho
    d.cakaj(50)
    d._skript("script.redimo_domov_povedz", {"text": "Pozor, dym v kuchyni.", "miestnost": "dom", "naliehave": True})
    d.cakaj(30)
    assert d.states("script.redimo_domov_povedz") == "on" and not pustene(d)
    d.cakaj(45)
    assert pustene(d) and stav(d, "zvoni") == "on"


# --- reštart, výpadok a zmena času -------------------------------------------------------------

@pytest.mark.parametrize("minut, zvoni", [(29, True), (32, False)])
def test_po_vypadku_zazvoni_do_pol_hodiny(minut, zvoni):
    d = rano("raz", najblizsie_obyvacka=f"{RANO - timedelta(minutes=minut):%Y-%m-%d %H:%M}:00")
    restart(d)
    d.cakaj(65)
    assert bool(pustene(d)) is zvoni and stav(d, "opakovanie") == ("raz" if zvoni else "vypnutý")
    assert not udalosti(d)


@pytest.mark.parametrize("meska, start, zvoni", [(29 * 60 + 50, 0, True), (30 * 60 + 20, 40, True), (30 * 60 + 20, 10, False)])
def test_po_starte_rozhodne_hned(meska, start, zvoni):
    """Rozhoduje, aký starý bol termín, keď Home Assistant začal štartovať, nie o minútu neskôr."""
    teraz = RANO.replace(second=30)
    d = rano("raz", teraz=teraz, najblizsie_obyvacka=f"{teraz - timedelta(seconds=meska):%Y-%m-%d %H:%M:%S}")
    restart(d, start)
    d.cakaj(1)
    assert bool(pustene(d)) is zvoni
    d.cakaj(120)
    assert stav(d, "zvoni") == ("on" if zvoni else "off")


def test_restart_pocas_zvonenia_nezabudne_povodnu_hlasitost():
    d = rano(teraz=RANO.replace(minute=35), najblizsie_obyvacka="2026-01-14 06:30:00",
             stavy={OBYVACKA: {"stav": "idle", "atributy": {"volume_level": 0.4}},
                    PREDTYM: {"stav": "2026-01-14", "atributy": {"povodne": {"obyvacka": {OBYVACKA: [0.3, False]}}}}})
    d.cakaj(90)
    assert pustene(d)
    povel(d, "Vypni", co="vypni")
    d.cakaj(5)
    assert hlasitost(d) == 0.3


def test_opakovany_budik_cez_dovolenku_mlci_jednorazovy_nie():
    for opak in ("každý deň", "raz"):
        d = rano(opak)
        d.zmen("input_boolean.redimo_domov_dovolenka", "on")
        d.cakaj(65)
        assert bool(pustene(d)) is (opak == "raz")


def test_budik_v_hodine_ktora_pri_posune_casu_nie_je():
    d = dom(datetime(2026, 3, 29, 3, 28, tzinfo=DOMA), opakovanie_obyvacka="každý deň", cas_obyvacka="02:30:00",
            najblizsie_obyvacka="2026-03-29 02:30:00")
    d.cakaj(119)
    assert not pustene(d)
    d.cakaj(10)
    assert pustene(d)
    povel(d, "Vypni", co="vypni")
    assert stav(d, "najblizsie") == "2026-03-30 02:30:00"


def test_v_hodine_ktora_je_dvakrat_zazvoni_raz():
    d = dom(datetime(2026, 10, 25, 2, 29, tzinfo=DOMA), opakovanie_obyvacka="každý deň", cas_obyvacka="02:30:00",
            najblizsie_obyvacka="2026-10-25 02:30:00")
    d.cakaj(65)
    assert pustene(d)
    povel(d, "Vypni", co="vypni")
    assert stav(d, "najblizsie") == "2026-10-26 02:30:00"


@pytest.mark.parametrize("udaje", [{"minut": 10}, {"cas": "02:30"}])
def test_v_druhej_z_dvoch_rovnakych_hodin_plati_druhy_cas(udaje):
    d = dom(Cas(2026, 10, 25, 2, 20, tzinfo=DOMA, fold=1))
    assert nastav(d, **udaje)["veta"] == "Dobre, zobudím vás dnes o pol tretej v noci."
    d.cakaj(9 * 60 + 50)
    assert not pustene(d) and stav(d, "opakovanie") == "raz"
    d.cakaj(20)
    assert pustene(d)
    povel(d, "Odloz")
    pocet = len(pustene(d))
    d.cakaj(9 * 60)
    assert len(pustene(d)) == pocet and stav(d, "opakovanie") == "raz"
    d.cakaj(120)
    assert len(pustene(d)) > pocet


# --- viac ľudí v jednej izbe -------------------------------------------------------------------

DRUHY, TRETI = "obyvacka_druhy", "obyvacka_treti"


def dvaja(prvy="06:30:00", druhy="06:30:00", teraz=RANO, opak="každý deň", druhy_opak="raz", **k):
    """Janin budík je prvý, Petrov druhý, oba v obývačke."""
    den = teraz.strftime("%Y-%m-%d")
    return dom(teraz, **{"opakovanie_obyvacka": opak, "cas_obyvacka": prvy, "najblizsie_obyvacka": f"{den} {prvy}",
                         "pre_obyvacka": "Jana", f"opakovanie_{DRUHY}": druhy_opak, f"cas_{DRUHY}": druhy,
                         f"najblizsie_{DRUHY}": f"{den} {druhy}", f"pre_{DRUHY}": "Peter", **k})


def test_kazdy_ma_svoj_budik_a_cudzi_sa_neprepise():
    d = dom()
    veta = povel(d, "Nastav", cas="06:00", opakovanie="pracovné dni", kto="Janu")
    assert veta.startswith("Dobre, budík (Jana) je na pracovné dni o šiestej")
    assert povel(d, "Nastav", cas="06:30", kto="Petra") == "Dobre, zobudím Petra zajtra o pol siedmej ráno."
    assert [(stav(d, "pre", i), stav(d, "cas", i), stav(d, "opakovanie", i)) for i in ("obyvacka", DRUHY)] == [
        ("Jana", "06:00:00", "pracovné dni"), ("Peter", "06:30:00", "raz")]
    assert povel(d, "Nastav", cas="07:00", kto="Petra").endswith("Petra zajtra o siedmej ráno.")
    assert stav(d, "cas", DRUHY) == "07:00:00"
    veta = povel(d, "Nastav", cas="05:00")                                     # hlasová jednotka nevie, kto hovorí
    assert veta == ("Dobre, zobudím vás zajtra o piatej ráno. Budík na pracovné dni o šiestej ráno (Jana) zazvoní tiež. Ak nemá, "
                    "povedzte: vynechaj zajtra budík o šiestej.") and stav(d, "pre", TRETI) == ""
    veta = povel(d, "Nastav", cas="08:00", kto="Emu")
    assert veta.startswith("Viac budíkov už v tejto izbe mať neviem. Zapnuté sú: na pracovné dni o šiestej ráno (Jana); ")
    assert povel(d, "Kedy") == ("Budík (Jana) zazvoní zajtra o šiestej ráno. Je na pracovné dni. "
                                "Budík (Peter) zazvoní zajtra o siedmej ráno. Budík zazvoní zajtra o piatej ráno.")


def test_povel_z_vlastneho_uctu_plati_pre_vlastny_budik():
    ucty = {f"person.vzor_{meno}": {"stav": "home", "atributy": {"user_id": ucet, "device_trackers": [f"device_tracker.vzor_telefon_{meno}"]}}
            for meno, ucet in (("jana", "u1"), ("peter", "u2"))}
    d = dom(stavy=ucty)
    for d.ucet, cas in (("u1", "06:00"), ("u2", "07:00")):
        povel(d, "Nastav", cas=cas)
    assert [(stav(d, "pre", i), stav(d, "cas", i)) for i in ("obyvacka", DRUHY)] == [("Jana", "06:00:00"), ("Peter", "07:00:00")]
    assert povel(d, "Zrus") == "Dobre, budík zajtra o siedmej ráno (Peter) je zrušený." and stav(d, "opakovanie") == "raz"
    assert povel(d, "Zrus").startswith("Pre meno Peter tu budík nemám. Zapnuté sú: o šiestej ráno (Jana).")
    assert stav(d, "opakovanie") == "raz"


def test_cudzi_budik_sa_nezrusi_potichu():
    """„Zajtra ma nebuď“ z hlasovej jednotky pri dvoch budíkoch: nezruší nič a povie, ako vybrať jeden."""
    d = dvaja(teraz=VECER, prvy="06:00:00", najblizsie_obyvacka="2026-01-15 06:00:00",
              **{f"najblizsie_{DRUHY}": "2026-01-15 06:30:00"})
    zoznam = ("Budíkov je tu viac, nič som nezrušila. Zapnuté sú: na každý deň o šiestej ráno (Jana); o pol siedmej ráno (Peter). "
              "Povedzte napríklad: ")
    assert povel(d, "Vynechaj", den="zajtra") == zoznam + "vynechaj zajtra budík o šiestej."
    assert povel(d, "Zrus") == zoznam + "zruš budík o šiestej."
    assert povel(d, "Zrus", cas="08:00").startswith("Budík o tomto čase tu nemám. Zapnuté sú")
    assert [stav(d, "opakovanie", i) for i in ("obyvacka", DRUHY)] == ["každý deň", "raz"]
    assert povel(d, "Vynechaj", den="zajtra", cas="06:00") == (
        "Dobre, zajtra vás budiť nebudem. Najbližšie zazvoní v piatok o šiestej ráno.")
    assert povel(d, "Zrus", cas="06:00", minuta=30) == "Dobre, budík zajtra o pol siedmej ráno (Peter) je zrušený."
    assert (stav(d, "opakovanie"), stav(d, "opakovanie", DRUHY)) == ("každý deň", "vypnutý")


def test_aplikacia_meni_presne_ten_budik_ktory_ma_clovek_pred_ocami():
    d = dvaja(teraz=VECER, najblizsie_obyvacka="2026-01-15 06:30:00", **{f"najblizsie_{DRUHY}": "2026-01-15 06:30:00"})
    assert nastav(d, cas="07:10", opakovanie="raz", miestnost="obyvacka", budik=DRUHY)["ok"]
    assert (stav(d, "cas"), stav(d, "cas", DRUHY), stav(d, "pre", DRUHY)) == ("06:30:00", "07:10:00", "Peter")
    zrus = d._skript(f"script.{B}zrus", {"miestnost": "obyvacka", "budik": DRUHY})
    d.cakaj(5)
    assert zrus["odpoved"]["ok"] and [stav(d, "opakovanie", i) for i in ("obyvacka", DRUHY)] == ["každý deň", "vypnutý"]
    for skript, udaje in (("nastav", {"cas": "05:00"}), ("zrus", {})):           # budík inej izby cez túto izbu nejde
        beh = d._skript(f"script.{B}{skript}", {**udaje, "miestnost": "obyvacka", "budik": "detska"})
        d.cakaj(5)
        assert not beh["odpoved"]["ok"] and beh["odpoved"]["veta"].startswith("Taký budík tu nemám.")
    assert stav(d, "opakovanie") == "každý deň" and stav(d, "cas") == "06:30:00"


def test_kto_vstal_skor_nevypne_budik_druhemu():
    d = dvaja(druhy="07:00:00", teraz=RANO.replace(minute=0))
    assert povel(d, "Vypni", co="hore").startswith(
        "Dobre. Budíky ostávajú, neviem, ktorý je váš. Zapnuté sú: na každý deň o pol siedmej")
    d.cakaj(31 * 60)
    assert pustene(d) and stav(d, "zvoni") == "on"


def test_dva_budiky_v_tej_istej_minute_zvonia_raz_a_naraz_sa_vypnu():
    d = dvaja()
    d.cakaj(5 * 60)
    zaciatky = [t for t, e, _ in pustene(d) if e == OBYVACKA]
    assert zaciatky[0] == 60 and all(b - a > 5 for a, b in zip(zaciatky, zaciatky[1:])), "melódia sa púšťa dvakrát"
    zaznelo = unquote(str(d.sluzby_volane("assist_satellite.announce")).replace("+", " "))
    assert "Jana a Peter, je pol siedmej, čas vstávať." in zaznelo
    assert povel(d, "Vypni", co="vypni") == "Budík je vypnutý. Dobré ráno. Zvonil aj pre meno Peter."
    d.cakaj(300)
    assert len(udalosti(d)) == 1 and d.states(OBYVACKA) == "idle" and hlasitost(d) == 0.3
    assert [(stav(d, "opakovanie", i), stav(d, "najblizsie", i)) for i in ("obyvacka", DRUHY)] == [
        ("každý deň", "2026-01-15 06:30:00"), ("vypnutý", "2026-01-15 06:30:00")]


def test_spolocne_odlozeny_budik_zazvoni_znova_obom():
    d = dvaja()
    d.cakaj(70)
    povel(d, "Odloz")
    d.cakaj(5)
    assert [stav(d, "najblizsie", i)[11:16] for i in ("obyvacka", DRUHY)] == ["06:40", "06:40"] and d.states(OBYVACKA) == "idle"
    d.cakaj(10 * 60)
    assert stav(d, "zvoni") == "on"


def test_druhy_budik_zazvoni_aj_ked_prvy_nikto_nevypol():
    d = dvaja(druhy="06:35:00")
    d.cakaj(8 * 60)
    assert stav(d, "zvoni") == "on" and stav(d, "opakovanie", DRUHY) == "raz"
    assert povel(d, "Vypni", co="vypni") == "Budík je vypnutý. Dobré ráno."
    d.cakaj(60)
    assert stav(d, "zvoni", DRUHY) == "on" and stav(d, "zvoni") == "off"


def test_jednorazovy_budik_zvoni_namiesto_opakovaneho_a_po_zruseni_sa_opakovany_vrati():
    d = dom(opakovanie_obyvacka="každý deň", cas_obyvacka="06:30:00", najblizsie_obyvacka="2026-01-15 06:30:00")
    zobud = "Dobre, zobudím vás zajtra o ôsmej ráno. Budík na každý deň o pol siedmej ráno zajtra nezazvoní."
    assert povel(d, "Nastav", cas="08:00", den="zajtra", cast="rano") == zobud
    assert (stav(d, "najblizsie"), stav(d, "najblizsie", DRUHY)) == ("2026-01-16 06:30:00", "2026-01-15 08:00:00")
    assert povel(d, "Nastav", cas="09:00", den="zajtra", cast="rano").endswith(
        "Budík na každý deň o pol siedmej ráno zajtra nezazvoní.")
    assert povel(d, "Zrus", cas="09:00") == ("Dobre, budík zajtra o deviatej dopoludnia je zrušený. "
                                             "Budík na každý deň o pol siedmej ráno zazvoní ako zvyčajne.")
    assert stav(d, "najblizsie") == "2026-01-15 06:30:00" and stav(d, "opakovanie", DRUHY) == "vypnutý"
    povel(d, "Nastav", cas="08:00", den="zajtra")                              # a to isté, keď ho niekto vypne prepínačom
    d.zmen(entita(f"opakovanie_{DRUHY}"), "vypnutý")
    d.cakaj(3)
    assert stav(d, "najblizsie") == "2026-01-15 06:30:00"
    povel(d, "Nastav", cas="08:00", den="zajtra")
    assert "budík zajtra o ôsmej ráno je zrušený." in povel(d, "Vynechaj", den="zajtra")
    d.cakaj(5)
    assert stav(d, "najblizsie") == "2026-01-16 06:30:00", "kto nechce, aby ho dom zajtra budil, nechce ani ten opakovaný"


def test_po_jednorazovom_budiku_opakovany_v_ten_den_nezazvoni():
    d = rano(teraz=RANO.replace(hour=4))
    povel(d, "Nastav", cas="05:00")
    d.teraz = RANO.replace(hour=4, minute=59)
    d.cakaj(70)
    assert pustene(d) and povel(d, "Vypni", co="vypni") == "Budík je vypnutý. Dobré ráno."
    d.cakaj(10)
    pocet = len(pustene(d))
    d.teraz = RANO
    d.cakaj(300)
    assert len(pustene(d)) == pocet and stav(d, "najblizsie") == "2026-01-15 06:30:00"


# --- sviatky a voľno ---------------------------------------------------------------------------

KALENDAR, VOLNO = "calendar.vzor_rodina", f"sensor.{B}volno"


def ohlasene(d):
    """Vety, ktoré zazneli v dome. Každú povie viac izieb naraz, preto sa rátajú podľa chvíle."""
    zazneli = [(t, u["message"]) for t, s, u in d.volania if s == "assist_satellite.announce" and "message" in u]
    return [veta for _, veta in dict.fromkeys(zazneli)]


def pracovny(teraz, cas="06:30:00", najblizsie=None, udalosti=(), **k):
    """Budík na pracovné dni v dome so spoločným kalendárom. Udalosti sú trojice názov, prvý deň a deň po poslednom."""
    prof = profil()
    d = dom(teraz, uprav(prof, roly={**prof.roly, "kalendar.rodina": (KALENDAR,)}), stavy={VOLNO: "unknown"},
            opakovanie_obyvacka="pracovné dni", cas_obyvacka=cas,
            najblizsie_obyvacka=najblizsie or f"{teraz + timedelta(days=1):%Y-%m-%d} {cas}", **k)
    d.udalosti = list(udalosti)

    def kalendar(dom_, e, data):
        if d.udalosti is None:
            raise p.ChybaSluzby("kalendár neodpovedá")
        return {"events": [{"summary": n, "start": od, "end": do} for n, od, do in d.udalosti]}
    d.odpovede["calendar.get_events"] = kalendar
    return d


@pytest.mark.parametrize("rok, stvrtok, utorok", [(2026, "2026-04-02", "2026-04-07"), (2027, "2027-03-25", "2027-03-30"),
                                                  (2028, "2028-04-13", "2028-04-18")])
def test_pracovne_dni_vynechaju_velky_piatok_aj_pondelok(rok, stvrtok, utorok):
    vecer = datetime.fromisoformat(stvrtok + "T22:00").replace(tzinfo=DOMA)
    d = dom(vecer)
    veta = povel(d, "Nastav", cas="06:30", opakovanie="pracovné dni")
    assert veta == "Dobre, budík je na pracovné dni o pol siedmej ráno. Prvý raz zazvoní v utorok. Zajtra je sviatok, Veľký piatok."
    assert stav(d, "najblizsie") == utorok + " 06:30:00"
    assert povel(d, "Kedy") == ("Budík zazvoní v utorok o pol siedmej ráno. Je na pracovné dni. Zajtra je sviatok, Veľký piatok.")


@pytest.mark.parametrize("teraz, potom", [
    (datetime(2027, 1, 5, 22, tzinfo=DOMA), "2027-01-07"), (datetime(2026, 12, 23, 22, tzinfo=DOMA), "2026-12-28"),
    (datetime(2026, 11, 16, 22, tzinfo=DOMA), "2026-11-17"), (datetime(2027, 8, 31, 22, tzinfo=DOMA), "2027-09-01")])
def test_sviatok_uprostred_tyzdna_a_statny_sviatok_v_ktory_sa_pracuje(teraz, potom):
    d = dom(teraz)
    povel(d, "Nastav", cas="06:30", opakovanie="pracovné dni")
    assert stav(d, "najblizsie") == potom + " 06:30:00"


def test_cez_sviatok_mlci_a_na_druhy_den_zazvoni():
    """Budík nastavený skôr, než dom sviatky poznal: rozhodne sa ešte aj v tej minúte."""
    d = pracovny(datetime(2027, 1, 6, 6, 29, tzinfo=DOMA), najblizsie="2027-01-06 06:30:00")
    d.cakaj(60 * 60)
    assert not pustene(d) and not udalosti(d) and stav(d, "opakovanie") == "pracovné dni"
    assert stav(d, "najblizsie") == "2027-01-07 06:30:00"
    d.teraz = datetime(2027, 1, 7, 6, 29, tzinfo=DOMA)
    d.cakaj(70)
    assert pustene(d)


@pytest.mark.parametrize("opak", ["raz", "každý deň"])
def test_budik_nastaveny_rucne_na_sviatok_zazvoni(opak):
    d = dom(datetime(2027, 1, 5, 22, tzinfo=DOMA))
    povel(d, "Nastav", cas="06:30", den="zajtra", opakovanie=opak)
    assert stav(d, "najblizsie") == "2027-01-06 06:30:00"
    d.teraz = datetime(2027, 1, 6, 6, 29, tzinfo=DOMA)
    d.cakaj(70)
    assert pustene(d)


def test_stary_budik_po_aktualizacii_zvoni_aj_cez_sviatok_a_dom_to_povie_vopred():
    """Dom, v ktorom budík bežal pred touto voľbou, má prvú hodnotu a zvoní ako doteraz, kým človek nepovie inak."""
    assert f"input_select.{B}sviatky" in p.nacitane()["budik"].len_novy
    prve = p.vypln(profil(), "budik")[0]["input_select"][B + "sviatky"]["options"][0]
    d = pracovny(datetime(2027, 1, 5, 18, 58, tzinfo=DOMA), sviatky=prve)
    d.cakaj(180)
    assert ohlasene(d)[0].startswith("Zajtra je sviatok, Traja králi, a budík na pracovné dni o pol siedmej ráno aj tak zazvoní. "
                                     "Ak nemá, povedzte: zajtra ma nebuď.")
    assert stav(d, "najblizsie") == "2027-01-06 06:30:00"
    assert povel(d, "Volby", sviatky="nezvoní").startswith("Dobre, budík na pracovné dni cez sviatky a voľno v kalendári nezazvoní.")
    d.cakaj(2)
    assert stav(d, "najblizsie") == "2027-01-07 06:30:00"
    povel(d, "Volby", sviatky="zvoní")
    d.cakaj(2)
    assert stav(d, "najblizsie") == "2027-01-06 06:30:00"


def test_vecer_vopred_povie_ze_pre_sviatok_nezazvoni_a_len_raz():
    d = pracovny(datetime(2027, 1, 5, 18, 58, tzinfo=DOMA), najblizsie="2027-01-07 06:30:00")
    d.cakaj(180)
    d.start()
    d.cakaj(60)
    assert ohlasene(d) == ["Zajtra je sviatok, Traja králi, preto budík na pracovné dni nezazvoní. Ak vás mám zobudiť, povedzte: "
                    "zobuď ma zajtra o pol siedmej."]
    assert povel(d, "Nastav", cas="06:30", den="zajtra") == "Dobre, zobudím vás zajtra o pol siedmej ráno."
    assert stav(d, "opakovanie") == "pracovné dni" and stav(d, "najblizsie", DRUHY) == "2027-01-06 06:30:00"


def test_volno_z_kalendara_vynecha_a_ked_odpadne_zazvoni():
    d = pracovny(STREDA.replace(hour=20), udalosti=[
        ("Dovolenka", "2026-01-15", "2026-01-17"), ("Schváliť dovolenku", "2026-01-19", "2026-01-20"),
        ("Voľno od deviatej", "2026-01-19T09:00:00+00:00", "2026-01-19T12:00:00+00:00")])
    d.start()
    d.cakaj(5)
    assert stav(d, "najblizsie") == "2026-01-19 06:30:00"
    d.udalosti = []
    d.cakaj(3600)
    assert stav(d, "najblizsie") == "2026-01-15 06:30:00"


def test_dlhe_volno_budik_nevypne():
    d = pracovny(STREDA.replace(hour=20), udalosti=[("Voľno", "2026-01-01", "2026-04-01")])
    d.start()
    d.cakaj(5)
    assert stav(d, "opakovanie") == "pracovné dni" and stav(d, "najblizsie") == "2026-02-20 06:30:00"      # ďalej kalendár nečíta


def test_volno_s_menom_plati_len_pre_budik_toho_cloveka():
    d = pracovny(STREDA.replace(hour=20), udalosti=[("Jana voľno", "2026-01-15", "2026-01-16")], pre_obyvacka="Jana",
                 **{f"opakovanie_{DRUHY}": "pracovné dni", f"cas_{DRUHY}": "07:00:00", f"najblizsie_{DRUHY}": "2026-01-15 07:00:00",
                    f"pre_{DRUHY}": "Peter"})
    d.start()
    d.cakaj(5)
    assert (stav(d, "najblizsie"), stav(d, "najblizsie", DRUHY)) == ("2026-01-16 06:30:00", "2026-01-15 07:00:00")


def test_kalendar_ktory_viac_nez_den_neodpoveda_budik_neumlci():
    d = pracovny(STREDA.replace(hour=3), udalosti=[("Voľno", "2026-01-16", "2026-01-17")], najblizsie="2026-01-14 06:30:00")
    d.start()
    d.cakaj(5)
    d.udalosti = None
    d.zmen(entita("najblizsie_obyvacka"), "2026-01-19 06:30:00")                # piatok je voľno
    d.teraz = STREDA.replace(day=15, hour=4)
    d.cakaj(3600)
    assert stav(d, "najblizsie") == "2026-01-15 06:30:00"                        # štvrtok voľno nie je
    d.zmen(entita("najblizsie_obyvacka"), "2026-01-19 06:30:00")
    d.zmen(entita("vynechat_obyvacka"), "2026-01-15")
    d.cakaj(3600)
    assert stav(d, "najblizsie") == "2026-01-16 06:30:00", "dva dni stará odpoveď už neplatí a budík radšej zazvoní"


def test_prepocet_sa_nedotkne_zvoniaceho_odlozeneho_ani_hned_zvoniaceho():
    d = pracovny(datetime(2027, 1, 6, 6, 59, tzinfo=DOMA), cas="07:07:00", najblizsie="2027-01-06 07:07:00", sviatky="zvoní")
    d.cakaj(8 * 60 + 10)                                                       # prepočet ide v tej istej minúte
    assert stav(d, "zvoni") == "on"
    povel(d, "Odloz", minuty=30)
    povel(d, "Volby", sviatky="nezvoní")
    d.cakaj(5)
    assert stav(d, "najblizsie") == "2027-01-06 07:37:00"


# --- večerná otázka ----------------------------------------------------------------------------

def spytal_sa(d):
    return [veta for veta in ohlasene(d) if "Na koľkú?" in veta]


def pred_otazkou(teraz=STREDA.replace(hour=18, minute=58), **k):
    return dom(teraz, **{"otazka": "on", **k})


def test_vecerna_otazka_je_vypnuta_kym_clovek_nepovie_ano():
    assert dict(p.nacitane()["budik"].nastavenia)[f"input_boolean.{B}otazka"] is False
    d = pred_otazkou(otazka="off")
    d.cakaj(300)
    assert not spytal_sa(d)
    assert povel(d, "Volby", otazka="áno") == (
        "Dobre, večer sa opýtam, na koľkú nastaviť budík, keď na ďalší pracovný deň žiadny nebude.")
    assert d.states(f"input_boolean.{B}otazka") == "on"


def test_na_otazku_nikto_neodpovie_a_nic_sa_nestane():
    d = pred_otazkou()
    d.cakaj(300)
    d.start()
    d.cakaj(2 * 3600)
    assert spytal_sa(d) == ["Zajtra je pracovný deň a budík nie je nastavený. Na koľkú? Povedzte napríklad: "
                            "zobuď ma zajtra o pol siedmej."]
    assert stav(d, "opakovanie") == "vypnutý"


@pytest.mark.parametrize("teraz, k", [
    (STREDA.replace(day=16, hour=18, minute=58), {}),                                                     # zajtra je sobota
    (datetime(2027, 1, 5, 18, 58, tzinfo=DOMA), {}),                                                     # a tu sviatok
    (STREDA.replace(hour=18, minute=58), {"opakovanie_obyvacka": "raz", "cas_obyvacka": "06:30:00",
                                          "najblizsie_obyvacka": "2026-01-15 06:30:00"}),
    (STREDA.replace(hour=18, minute=58), {"opakovanie_obyvacka": "každý deň", "cas_obyvacka": "06:30:00",
                                          "najblizsie_obyvacka": "2026-01-16 06:30:00", "vynechat_obyvacka": "2026-01-15"})])
def test_neopyta_sa_ked_netreba(teraz, k):
    d = pred_otazkou(teraz, **k)
    d.cakaj(300)
    assert not spytal_sa(d)


# --- zmena v aplikácii -------------------------------------------------------------------------

def test_zmena_v_aplikacii_prepocita_najblizsie_zvonenie():
    d = dom(opakovanie_obyvacka="vypnutý", cas_obyvacka="06:30:00", najblizsie_obyvacka="2026-01-14 21:55:00")
    d.zmen(entita("opakovanie_obyvacka"), "pracovné dni")
    d.cakaj(3)
    assert stav(d, "najblizsie") == "2026-01-15 06:30:00" and not pustene(d)
    d.zmen(entita("cas_obyvacka"), "22:15:00")
    d.cakaj(3)
    assert stav(d, "najblizsie") == "2026-01-14 22:15:00"


def test_nacitanie_po_restarte_nie_je_zmena():
    d = rano(teraz=RANO.replace(minute=40), najblizsie_obyvacka="2026-01-14 06:30:00")
    d.zmen(entita("cas_obyvacka"), "unavailable")
    d.zmen(entita("cas_obyvacka"), "06:30:00")
    d.cakaj(5)
    assert stav(d, "najblizsie") == "2026-01-14 06:30:00"


@pytest.mark.parametrize("prepinac, na", [("opakovanie_obyvacka", "vypnutý"), ("zvoni_obyvacka", "off")])
def test_vypnutie_v_aplikacii_zvonenie_uprace(prepinac, na):
    d = rano()
    d.cakaj(75)
    d.zmen(entita(prepinac), na)
    d.cakaj(30)
    assert d.states(OBYVACKA) == "idle" and hlasitost(d) == 0.3
    assert udalosti(d) == [{"miestnost": "obyvacka", "kto": "clovek"}] and stav(d, "zvoni") == "off"


# --- svitanie ----------------------------------------------------------------------------------

def svitanie(teraz=RANO.replace(minute=5), lampa="off", **k):
    """Svetlo má 20 minút pred budíkom začať, teda o desať minút sedem."""
    return rano(teraz=teraz, prof=profil(svetla=(LAMPA, "light.vzor_obycajne")), stavy={
        LAMPA: lampa if isinstance(lampa, dict) else {"stav": lampa}, "light.vzor_obycajne": {
            "stav": "off", "atributy": {"supported_color_modes": ["onoff"]}}}, **k)


def jas(d):
    return d.stavy[LAMPA]["atributy"].get("brightness")


def test_svetlo_pomaly_pridava_a_s_budikom_svieti_naplno():
    d = svitanie()
    d.cakaj(4 * 60 + 59)
    assert d.states(LAMPA) == "off"
    d.cakaj(5)
    assert (d.states(LAMPA), jas(d)) == ("on", 3)
    priebeh = []
    for _ in range(19):
        d.cakaj(60)
        priebeh.append(jas(d))
    assert priebeh == sorted(priebeh) and priebeh[9] < 100 and d.states("light.vzor_obycajne") == "off"
    d.cakaj(60)
    assert jas(d) == 255 and d.states("light.vzor_obycajne") == "on" and pustene(d)


@pytest.mark.parametrize("na, atributy", [("off", {}), ("on", {"brightness": 200}), ("on", {"brightness": 3})])
def test_co_clovek_zmeni_pocas_svitania_ostane(na, atributy):
    d = svitanie()
    d.cakaj(16 * 60)
    zmen_svetlo(d, LAMPA, na, **atributy)
    d.cakaj(12 * 60)
    assert d.states(LAMPA) == na and (na == "off" or jas(d) == atributy["brightness"])


def test_svetlo_ktore_uz_svieti_nechava():
    d = svitanie(lampa={"stav": "on", "atributy": {"brightness": 40}})
    d.cakaj(25 * 60)
    assert jas(d) == 40


def test_svitanie_po_restarte_dobehne():
    d = svitanie(teraz=RANO.replace(minute=20, second=30), lampa={"stav": "on", "atributy": {"brightness": 40}})
    d.start()
    d.cakaj(5)
    assert 70 < jas(d) < 90
    d.cakaj(10 * 60)
    assert jas(d) == 255


def test_svitanie_sa_nespusta_pre_kratky_ani_odlozeny_budik():
    d = svitanie(teraz=RANO.replace(minute=0), svitanie=5)
    povel(d, "Nastav", minuty=4)
    d.cakaj(3 * 60)
    assert d.states(LAMPA) == "off"
    d.cakaj(70)
    d.zmen(LAMPA, "off")
    povel(d, "Odloz")
    d.cakaj(9 * 60)
    assert d.states(LAMPA) == "off"


def test_zruseny_budik_svitanie_zastavi():
    d = svitanie()
    d.cakaj(8 * 60)
    povel(d, "Vypni", co="hore")
    predtym = jas(d)
    d.cakaj(40 * 60)
    assert jas(d) == predtym and not pustene(d)


@pytest.mark.parametrize("zamer, sloty", [("Zrus", {}), ("Vypni", {"co": "hore"}), ("Nastav", {"cas": "08:00"}), ("Vynechaj", {"den": "dnes"})])
def test_po_zruseni_alebo_presune_svetlo_zhasne(zamer, sloty):
    d = svitanie()
    d.cakaj(16 * 60 + 20)
    assert d.states(LAMPA) == "on"
    povel(d, zamer, **sloty)
    d.cakaj(5)
    assert d.states(LAMPA) == "off"


def test_po_zruseni_ostane_svetlo_ktore_clovek_zmenil():
    d = svitanie()
    d.cakaj(16 * 60 + 20)
    zmen_svetlo(d, LAMPA, "on", brightness=200)
    povel(d, "Zrus")
    d.cakaj(120)
    assert (d.states(LAMPA), jas(d)) == ("on", 200)


def test_po_zazvoneni_svetlo_ostane_svietit():
    d = svitanie(teraz=RANO.replace(minute=5))
    d.cakaj(25 * 60 + 5)
    povel(d, "Vypni", co="vypni")
    d.cakaj(120)
    assert (d.states(LAMPA), jas(d)) == ("on", 255)


def test_svetlo_patri_svojej_izbe():
    prof = profil(OBYVACKA, DETSKA, svetla=(LAMPA, "light.vzor_detska"))
    d = rano(teraz=RANO.replace(minute=5), izba="detska", prof=prof, stavy={
        LAMPA: {"stav": "off", "oblast": "vzor_obyvacka"}, "light.vzor_detska": {"stav": "off", "oblast": "vzor_detska"}})
    d.cakaj(10 * 60)
    assert (d.states(LAMPA), d.states("light.vzor_detska")) == ("off", "on")


# --- melódia -----------------------------------------------------------------------------------

def test_melodia_je_vzdy_rovnaka_mala_a_mierna():
    cesta = p.nacitane()["budik"].cesta / "vytvor_melodiu.py"
    popis = importlib.util.spec_from_file_location("vytvor_melodiu", cesta)
    m = importlib.util.module_from_spec(popis)
    popis.loader.exec_module(m)
    zvuk = m.melodia()
    modul = p.nacitane()["budik"]
    ((subor, program),) = modul.zvuky
    assert MELODIA == f"media-source://media_source/local/redimo_domov/{subor}" and p.km.vyrob_zvuk(modul, subor, program) == zvuk
    assert len(zvuk) < 200_000
    with wave.open(io.BytesIO(zvuk)) as w:
        assert (w.getnchannels(), w.getsampwidth()) == (1, 2) and 8 < w.getnframes() / w.getframerate() < 9
        data = w.readframes(w.getnframes())
    vzorky = [int.from_bytes(data[i:i + 2], "little", signed=True) for i in range(0, len(data), 2)]
    assert 26000 < max(map(abs, vzorky)) < 26300 and abs(vzorky[0]) < 50 and vzorky[-1] == 0
