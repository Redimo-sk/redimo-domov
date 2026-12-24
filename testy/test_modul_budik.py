"""Správanie modulu budik vo virtuálnom čase: nastavenie, budenie, náhrady, reštart, svitanie a melódia."""
import importlib.util
import io
import wave
from datetime import datetime, timedelta, timezone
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
    druh = {"opakovanie": "input_select", "zvoni": "input_boolean", "radio": "input_boolean",
            "stanica": "input_text", "cas": "input_datetime", "najblizsie": "input_datetime", "vynechat": "input_datetime"}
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
    d = rano()
    d.cakaj(70)
    povel(d, "Nastav", minuty=30)
    d.cakaj(60)
    assert d.states(OBYVACKA) == "idle" and stav(d, "najblizsie") == "2026-01-14 07:00:00" and stav(d, "opakovanie") == "raz"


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
