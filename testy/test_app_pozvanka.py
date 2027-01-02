"""Pozvánka QR priamo z aplikácie: čerstvé potvrdenie, jednorazový kód, správa po použití a zoznam zariadení s odhlásením.
Dom, ľudia a telefóny sú zo skúšky servera aplikácie (testy/test_app.py)."""
import contextlib
import hashlib
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pytest

from testy.test_app import Telefon, app, cakaj, kanal, kd, over, posun, svet, teraz  # noqa: F401 - svet je pre všetky skúšky


def podpis(t, vyzva, osoba, ucel="potvrdenie"):
    """Podpis potvrdenia pozvánky pre iného člena: jeho číslo je v podpísanom texte."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    text = app.na_podpis(ucel, t.svet.jadro._domacnost.cislo, t.svet.jadro.odtlacok, vyzva, osoba)
    return app.b64url(t.kluc.sign(text, ec.ECDSA(hashes.SHA256())))


def potvrd(t, ucel="potvrdenie", osoba=""):
    """Človek odomkol telefón a ten podpísal novú výzvu kľúčom zariadenia, pri pozvánke pre iného člena aj s jeho číslom."""
    vyzva = t.volaj("POST", "/zariadenie/vyzva", {"id": t.id}).json["vyzva"]
    return t.post("/zariadenie/potvrd", vyzva=vyzva, osoba=osoba,
                  podpis=podpis(t, vyzva, osoba, ucel) if osoba else t.podpis(ucel, vyzva))


def vydaj(t, **polia):
    assert potvrd(t, osoba=polia.get("osoba", "")).kod == 200
    return t.post("/app/pozvanka", **polia)


def kod(o):
    assert o.kod == 200, o.telo
    return parse_qs(urlsplit(o.json["odkaz"]).query)["kod"][0]


def ms(kedy):
    return int(kedy.timestamp() * 1000)


def test_dalsie_vlastne_zariadenie_a_zoznam_s_odhlasenim(svet):
    peter = svet.telefon("Peter")
    o = vydaj(peter)
    over(o.json, ("/app/pozvanka", "post"), "pozvánka")
    assert (o.json["meno"], o.json["sekund"], o.json["do"]) == ("Peter", 600, ms(teraz() + timedelta(minutes=10)))
    udaje = parse_qs(urlsplit(o.json["odkaz"]).query)
    assert udaje["dom"] == [svet.jadro._domacnost.cislo] and udaje["odtlacok"] == [svet.jadro.odtlacok]
    druhy = Telefon(svet)
    assert druhy.pridaj(kod(o), "Tablet Petra").json["meno"] == "Peter" and druhy.prihlas().kod == 200
    riadok = svet.mozog.db.jeden("SELECT * FROM aplikacia_pozvanky WHERE tvorca IS NOT NULL")
    assert riadok["tvorca"] == svet.osoba("peter") and riadok["pouzita"] and kod(o) not in json.dumps(riadok)  # len odtlačok
    z = peter.get("/app/zariadenia")
    over(z.json, ("/app/zariadenia", "get"), "zariadenia")
    assert {x["nazov"]: x["toto"] for x in z.json["zariadenia"]} == {"Telefón Peter": True, "Tablet Petra": False}
    assert "clenovia" not in z.json and all(x["pridane"] and x["naposledy"] for x in z.json["zariadenia"])
    o = peter.post("/app/zariadenia/odhlas", id=druhy.id)
    assert (o.kod, o.json["ok"]) == (200, True) and druhy.get("/app/dom.json").kod == 401
    assert peter.get("/app/dom.json").kod == 200 and [x["id"] for x in peter.get("/app/zariadenia").json["zariadenia"]] == [peter.id]


def test_pouzity_kod_povie_ze_ho_uz_niekto_pouzil_aj_pri_subehu(svet, monkeypatch):
    jana = svet.telefon("Jana")
    k = kod(vydaj(jana, osoba=svet.osoba("peter")))
    telefony, naraz = [Telefon(svet) for _ in range(2)], threading.Barrier(2)

    def otvor(t):
        naraz.wait()
        return t.pridaj(k, "Nový telefón")
    with ThreadPoolExecutor(2) as vlakna:
        odpovede = list(vlakna.map(otvor, telefony))
    assert sorted(o.kod for o in odpovede) == [200, 401]
    assert [o.json["sprava"] for o in odpovede if o.kod == 401] == [app.POUZITA]
    novy = next(t for t, o in zip(telefony, odpovede) if o.kod == 200)
    (s,) = cakaj(lambda: [s for s in svet.ha.spravy if "Nový telefón" in s["text"]])
    t = teraz().astimezone(ZoneInfo(svet.jadro.dom.profil.casove_pasmo))
    assert s["osoby"] == ["jana", "peter"] and s["sukromne"] is True                   # tvorca aj ten, komu patrí
    assert "Patrí: Peter." in s["text"] and f"Pridané {t.day}. {t.month}. o {t.hour}:{t.minute:02}." in s["text"]
    assert f"bin/domov aplikacia odhlas {novy.id}" in s["text"] and "v časti Zariadenia" in s["text"]
    posun(monkeypatch, minutes=11)                      # aj po vypršaní
    assert Telefon(svet).pridaj(k).json["sprava"] == app.POUZITA


def test_spravu_dostane_aj_tvorca(svet):
    """Tvorca je uložený pri pozvánke, správu dostane, aj keď nie je správca ani ten, komu zariadenie patrí."""
    svet.jadro._oznam_pridanie(svet.jadro.kto(svet.osoba("peter")), "Telefón", "abc234", svet.osoba("ema"))
    (s,) = cakaj(lambda: [s for s in svet.ha.spravy if "abc234" in s["text"]])
    assert s["osoby"] == ["ema", "jana", "peter"]


def test_vyprsany_zruseny_a_vymysleny_maju_spolocnu_vetu(svet, monkeypatch):
    jana, peter = svet.telefon("Jana"), svet.osoba("peter")
    prvy = kod(vydaj(jana, osoba=peter))
    druhy = kod(vydaj(jana, osoba=peter))               # vymenený: prvý tým prestal platiť
    o = jana.post("/app/pozvanka/zrus", osoba=peter)
    assert (o.kod, o.json) == (200, {"ok": True, "sprava": "Pozvánka je zrušená, kód už neplatí."})
    assert jana.post("/app/pozvanka/zrus", osoba=peter).json["sprava"] == "Platná pozvánka tu nebola."
    treti = kod(vydaj(jana, osoba=peter))
    posun(monkeypatch, minutes=10)
    t = Telefon(svet)
    odpovede = [t.pridaj(k) for k in (prvy, druhy, treti, "vymysleny")]
    assert [(o.kod, o.json) for o in odpovede] == [(401, {"ok": False, "sprava": app.STARA_POZVANKA})] * 4


def test_cudzi_clen_dieta_host_a_tablet(svet):
    peter, ema, hugo, tablet = (svet.telefon(k) for k in ("Peter", "Ema", "Hugo", None))
    o = vydaj(peter, osoba=svet.osoba("jana"))          # Peter nie je správca
    assert (o.kod, o.json["sprava"]) == (403, kd.NESMIE)
    assert peter.post("/app/pozvanka/zrus", osoba=svet.osoba("jana")).kod == 403
    for t in (ema, hugo, tablet):
        o = vydaj(t)
        assert (o.kod, o.json["sprava"]) == (403, app.NEPOZVE)
        assert t.post("/app/pozvanka/zrus").kod == 403
    assert svet.mozog.db.riadky("SELECT odtlacok FROM aplikacia_pozvanky WHERE tvorca IS NOT NULL") == []
    z = peter.get("/app/zariadenia").json
    assert [x["id"] for x in z["zariadenia"]] == [peter.id] and "clenovia" not in z
    o = peter.post("/app/zariadenia/odhlas", id=ema.id)                 # cudzie zariadenie sa mu javí ako neexistujúce
    assert (o.kod, o.json) == (404, {"ok": False, "sprava": app.NIE_JE_ZARIADENIE}) and ema.get("/app/dom.json").kod == 200
    assert peter.post("/app/zariadenia/odhlas", id="neznam").json == o.json
    assert [x["id"] for x in tablet.get("/app/zariadenia").json["zariadenia"]] == [tablet.id]
    assert tablet.post("/app/zariadenia/odhlas", id=peter.id).kod == 404


def test_spravca_vidi_zariadenia_clenov_zrusi_ich_pozvanku_a_odhlasi_ich(svet):
    peter, ema, tablet = (svet.telefon(k) for k in ("Peter", "Ema", None))
    jana = svet.telefon("Jana")
    z = jana.get("/app/zariadenia").json
    over(z, ("/app/zariadenia", "get"), "správca")
    assert [(c["meno"], [x["id"] for x in c["zariadenia"]]) for c in z["clenovia"]] == [
        ("Ema", [ema.id]), ("Hugo", []), ("Peter", [peter.id]), ("Spoločný tablet", [tablet.id])]
    k = kod(vydaj(peter))
    assert jana.post("/app/pozvanka/zrus", osoba=svet.osoba("peter")).json["ok"] is True
    assert Telefon(svet).pridaj(k).json["sprava"] == app.STARA_POZVANKA
    for t in (ema, tablet):
        o = jana.post("/app/zariadenia/odhlas", id=t.id)
        assert (o.kod, o.json["ok"]) == (200, True) and t.get("/app/dom.json").kod == 401
    assert peter.get("/app/dom.json").kod == 200


def test_stary_podpis_alebo_podpis_na_iny_ucel_pozvanku_nevyda(svet, monkeypatch):
    jana, cudzi = svet.telefon("Jana"), Telefon(svet)
    o = jana.post("/app/pozvanka")
    assert (o.kod, o.json) == (403, {"ok": False, "sprava": app.POTVRDTE, "potvrdit": True})
    assert potvrd(jana).kod == 200
    posun(monkeypatch, minutes=2, seconds=1)
    assert jana.post("/app/pozvanka").json["potvrdit"] is True                  # potvrdenie staršie než dve minúty
    assert potvrd(jana, "prihlasenie").kod == 403 and potvrd(jana, "nove").kod == 403
    vyzva = jana.volaj("POST", "/zariadenie/vyzva", {"id": jana.id}).json["vyzva"]
    assert jana.post("/zariadenie/potvrd", vyzva=vyzva, podpis=cudzi.podpis("potvrdenie", vyzva)).kod == 403
    assert jana.post("/zariadenie/potvrd", vyzva=vyzva, podpis=jana.podpis("potvrdenie", vyzva)).kod == 403    # výzva platí raz
    o = potvrd(jana)
    over(o.json, ("/zariadenie/potvrd", "post"), "potvrdenie")
    assert o.json["do"] == ms(teraz() + timedelta(minutes=2))
    assert jana.post("/app/pozvanka").kod == 200
    assert jana.post("/app/pozvanka").kod == 403                                # jedno potvrdenie, jedna pozvánka
    assert jana.get("/app/dom.json").kod == 200                                 # nepodarené potvrdenie prihlásenie nekončí


def test_strop_pokusov_a_vydanych_kodov(svet, monkeypatch):
    jana, t = svet.telefon("Jana"), Telefon(svet)
    for _ in range(app.POKUSOV_KODU):
        assert t.pridaj("vymysleny").kod == 401
    platny = kod(vydaj(jana))
    o = t.pridaj(platny)
    assert (o.kod, o.json) == (429, {"ok": False, "sprava": app.PRIVELA_POKUSOV})
    monkeypatch.setattr(app, "OKNO_POKUSOV", 0)                                # o desať minút
    assert t.pridaj(platny).kod == 200                                          # kód sa pokusmi nepremrhal
    for _ in range(app.VYDANYCH - 1):
        kod(vydaj(jana))
    o = vydaj(jana)
    assert (o.kod, o.json) == (429, {"ok": False, "sprava": app.PRIVELA_POZVANOK})
    posun(monkeypatch, hours=1)
    kod(vydaj(jana))


def test_potvrdenie_plati_pre_cloveka_v_podpise_a_dve_minuty_od_vyzvy(svet, monkeypatch):
    jana, peter, ema, zaciatok = svet.telefon("Jana"), svet.osoba("peter"), svet.osoba("ema"), teraz()
    assert potvrd(jana, osoba=peter).kod == 200
    o = jana.post("/app/pozvanka", osoba=ema)           # kto má kópiu relácie, pre iného člena pozvánku nevydá
    assert (o.kod, o.json.get("potvrdit")) == (403, True)
    assert jana.post("/app/pozvanka", osoba=peter).kod == 403                  # potvrdenie sa tým minulo
    vyzva = jana.volaj("POST", "/zariadenie/vyzva", {"id": jana.id}).json["vyzva"]
    assert jana.post("/zariadenie/potvrd", vyzva=vyzva, osoba=peter, podpis=jana.podpis("potvrdenie", vyzva)).kod == 403
    vyzva = jana.volaj("POST", "/zariadenie/vyzva", {"id": jana.id}).json["vyzva"]
    posun(monkeypatch, seconds=55)
    o = jana.post("/zariadenie/potvrd", vyzva=vyzva, osoba=peter, podpis=podpis(jana, vyzva, peter))
    assert o.kod == 200 and o.json["do"] == ms(zaciatok + timedelta(minutes=2))    # od vzniku výzvy, nie od podpisu
    posun(monkeypatch, seconds=66)
    assert jana.post("/app/pozvanka", osoba=peter).json["potvrdit"] is True
    assert kod(vydaj(jana, osoba=peter))


def test_kod_neplati_ked_tvorca_prisiel_o_pravo_a_byvaly_clen_spravu_nedostane(svet):
    peter = svet.telefon("Peter")
    k = kod(vydaj(peter))
    svet.zmen("uprav", osoba=svet.osoba("peter"), uloha="dieta", miestnosti=["detska"], od=None, do=None, prava={})
    svet.jadro.obnov()
    o = Telefon(svet).pridaj(k)
    assert (o.kod, o.json["sprava"]) == (401, app.STARA_POZVANKA)
    svet.zmen("odober", osoba=svet.osoba("peter"))
    svet.jadro.obnov()
    assert svet.jadro._oznam_pridanie(svet.jadro.kto(svet.osoba("jana")), "Telefón", "abc345", svet.osoba("peter"))
    (s,) = cakaj(lambda: [s for s in svet.ha.spravy if "abc345" in s["text"]])
    assert s["osoby"] == ["jana"]                       # Peter má v zozname účtov ešte riadok


def test_zruseny_ani_vymeneny_kod_neprijme_ani_predosla_verzia_servera(svet):
    jana = svet.telefon("Jana")
    zruseny = kod(vydaj(jana, osoba=svet.osoba("peter")))
    assert jana.post("/app/pozvanka/zrus", osoba=svet.osoba("peter")).json["ok"] is True
    vymeneny = kod(vydaj(jana))
    kod(vydaj(jana))
    predosla = "UPDATE aplikacia_pozvanky SET pouzita=%s WHERE odtlacok=%s AND pouzita IS NULL AND do>%s"
    kedy = app.cas(teraz())
    for k in (zruseny, vymeneny):
        assert svet.mozog.db.zmen(predosla, kedy, hashlib.sha256(k.encode()).hexdigest(), kedy) == 0


class Sledovana:
    """Databáza, ako ju vidí server: vie, či sa v nej počítali vydané kódy, a s `vypadok` nevloží zariadenie."""

    def __init__(self, db, vypadok=False):
        self.db, self.pocital, self.vypadok = db, False, vypadok

    def __getattr__(self, meno):
        return getattr(self.db, meno)

    def jeden(self, sql, *args):
        self.pocital |= "COUNT(*)" in sql
        return self.db.jeden(sql, *args)

    def zmen(self, sql, *args):
        if self.vypadok and sql.startswith("INSERT INTO aplikacia_zariadenia"):
            raise RuntimeError("databáza sa reštartuje")
        return self.db.zmen(sql, *args)


def test_subezne_vydanie_neobide_strop_ani_nenecha_dva_platne_kody(svet, monkeypatch):
    jana, druhy = svet.telefon("Jana"), svet.telefon("Jana")
    for _ in range(app.VYDANYCH - 1):
        kod(vydaj(jana))
    assert potvrd(jana).kod == 200 and potvrd(druhy).kod == 200
    povodny, naraz = svet.jadro.sklad, threading.Barrier(2, timeout=5)

    def sklad(praca):
        """Kto spočítal vydané kódy, počká na druhého, až keď pustí databázu."""
        videl = []

        def sledovana(db):
            videl.append(Sledovana(db))
            return praca(videl[-1])
        try:
            return povodny(sledovana)
        finally:
            if any(x.pocital for x in videl):
                with contextlib.suppress(threading.BrokenBarrierError):
                    naraz.wait()
    monkeypatch.setattr(svet.jadro, "sklad", sklad)
    with ThreadPoolExecutor(2) as vlakna:
        odpovede = list(vlakna.map(lambda t: t.post("/app/pozvanka"), (jana, druhy)))
    assert sorted(o.kod for o in odpovede) == [200, 429]
    platne = svet.mozog.db.riadky("SELECT odtlacok FROM aplikacia_pozvanky WHERE tvorca=%s AND zrusena IS NULL",
                                  svet.osoba("jana"))
    assert len(platne) == 1


def test_kod_sa_nespotrebuje_ked_zariadenie_nepribudne(svet, monkeypatch):
    k, povodny, t = svet.pozvanka("Peter"), svet.jadro.sklad, Telefon(svet)
    monkeypatch.setattr(svet.jadro, "sklad", lambda praca: povodny(lambda db: praca(Sledovana(db, vypadok=True))))
    assert t.pridaj(k).kod == 503                       # výpadok medzi použitím kódu a vložením zariadenia
    monkeypatch.setattr(svet.jadro, "sklad", povodny)
    o = t.pridaj(k)
    assert o.kod == 200 and o.json["meno"] == "Peter", o.telo


def test_sprava_o_novom_zariadeni_pocka_na_home_assistant_aj_so_skutocnym_casom(svet, monkeypatch):
    zaciatok, oznamit = teraz(), "SELECT oznamit, pozval FROM aplikacia_zariadenia WHERE id=%s"
    svet.ha.vypadni()
    cakaj(lambda: not svet.jadro.dom.spojene)
    peter = svet.telefon("Peter")
    cakaj(lambda: not svet.jadro._oznamuje.locked())                           # pokus po pridaní sa nepodaril
    assert svet.mozog.db.jeden(oznamit, peter.id) == {"oznamit": 1, "pozval": None}
    posun(monkeypatch, minutes=30)
    svet.ha.zije = True
    cakaj(lambda: svet.jadro.dom.spojene)
    svet.jadro.oznam_pridane()                          # strážca to skúša každú sekundu
    (s,) = cakaj(lambda: [s for s in svet.ha.spravy if peter.id in s["text"]])
    t = zaciatok.astimezone(ZoneInfo(svet.jadro.dom.profil.casove_pasmo))
    assert f"Pridané {t.day}. {t.month}. o {t.hour}:{t.minute:02}." in s["text"] and "Patrí: Peter." in s["text"]
    cakaj(lambda: svet.mozog.db.jeden(oznamit, peter.id)["oznamit"] == 0)
    svet.jadro.oznam_pridane()
    assert len([s for s in svet.ha.spravy if peter.id in s["text"]]) == 1


def test_strop_pokusov_plati_aj_pri_subehu(svet, monkeypatch):
    t = Telefon(svet)
    for _ in range(app.POKUSOV_KODU - 1):
        assert t.pridaj("vymysleny").kod == 401
    naraz, povodne = threading.Barrier(2, timeout=3), svet.jadro._over

    def over(*args, **kw):
        with contextlib.suppress(threading.BrokenBarrierError):
            naraz.wait()                                # obe požiadavky sú už prijaté
        return povodne(*args, **kw)
    monkeypatch.setattr(svet.jadro, "_over", over)
    with ThreadPoolExecutor(2) as vlakna:
        odpovede = list(vlakna.map(lambda _: Telefon(svet).pridaj("vymysleny"), range(2)))
    assert sorted(o.kod for o in odpovede) == [401, 429]


def test_vyzvu_na_potvrdenie_prijme_len_prihlasenie_ktore_si_ju_vypytalo(svet):
    jana = svet.telefon("Jana")
    druhe = Telefon(svet)                               # to isté zariadenie prihlásené druhý raz, s vlastným csrf
    druhe.kluc, druhe.id = jana.kluc, jana.id
    assert druhe.prihlas().kod == 200 and druhe.csrf != jana.csrf
    vyzva = jana.volaj("POST", "/zariadenie/vyzva", {"id": jana.id}).json["vyzva"]
    assert druhe.post("/zariadenie/potvrd", vyzva=vyzva, podpis=jana.podpis("potvrdenie", vyzva)).kod == 403
    assert druhe.post("/app/pozvanka").json["potvrdit"] is True
    vyzva = Telefon(svet).volaj("POST", "/zariadenie/vyzva", {"id": jana.id}).json["vyzva"]      # bez prihlásenia
    assert druhe.post("/zariadenie/potvrd", vyzva=vyzva, podpis=druhe.podpis("potvrdenie", vyzva)).kod == 403
    vyzva = druhe.volaj("POST", "/zariadenie/vyzva", {"id": druhe.id}).json["vyzva"]
    assert druhe.post("/zariadenie/potvrd", vyzva=vyzva, podpis=druhe.podpis("potvrdenie", vyzva)).kod == 200
    assert druhe.post("/app/pozvanka").kod == 200


def test_pravo_odobrate_tesne_pred_pridanim_plati(svet, monkeypatch):
    """Listina, ktorá tvorcovi vezme právo po obnove členov a pred transakciou, platí: zariadenie nepribudne."""
    peter = svet.telefon("Peter")
    k, povodna, raz = kod(vydaj(peter)), svet.jadro.obnov, []

    def obnov():
        povodna()
        if not raz:                                     # listina príde hneď po prvej obnove pri pridaní
            raz.append(True)
            svet.zmen("uprav", osoba=svet.osoba("peter"), uloha="dieta", miestnosti=["detska"], od=None, do=None, prava={})
    monkeypatch.setattr(svet.jadro, "obnov", obnov)
    o = Telefon(svet).pridaj(k)
    assert (o.kod, o.json["sprava"]) == (401, app.STARA_POZVANKA)
    assert svet.mozog.db.riadky("SELECT id FROM aplikacia_zariadenia WHERE osoba=%s", svet.osoba("peter")) == [{"id": peter.id}]


def test_sprava_ktoru_nebolo_komu_poslat_pocka_na_dalsi_pokus(svet, monkeypatch):
    """Home Assistant sa obnovil skôr než telefóny: skript súkromnú správu nemal komu poslať, preto ostane v databáze."""
    povodna, pokusy, oznamit = svet.ha.sluzba, [], "SELECT oznamit FROM aplikacia_zariadenia WHERE id=%s"

    def sluzba(m):
        if m["domain"] != "script":
            return povodna(m)
        pokusy.append(m)
        return {"response": {"poslane": 0}}
    monkeypatch.setattr(svet.ha, "sluzba", sluzba)
    peter = svet.telefon("Peter")
    cakaj(lambda: pokusy and not svet.jadro._oznamuje.locked())
    assert pokusy[0]["return_response"] is True and svet.mozog.db.jeden(oznamit, peter.id)["oznamit"] == 1
    monkeypatch.setattr(svet.ha, "sluzba", povodna)
    svet.jadro.oznam_pridane()
    assert [s for s in svet.ha.spravy if peter.id in s["text"]]
    assert svet.mozog.db.jeden(oznamit, peter.id)["oznamit"] == 0


def test_dorucovanie_sprav_nezdrzi_strazcu(svet, monkeypatch, capsys):
    """Home Assistant, ktorý so správou mešká, nezdrží obnovu členov a zariadení: strážca na doručenie nečaká."""
    pusti = threading.Event()
    monkeypatch.setattr(svet.jadro, "oznam_pridane", lambda: pusti.wait(10))
    monkeypatch.setattr(app, "STAV", svet.priecinok / "stav")
    monkeypatch.setattr(app.os, "_exit", lambda kod: sys.exit(kod))
    zaciatok = time.monotonic()
    try:
        with pytest.raises(SystemExit):                 # po prvom kole sa strážca ukončí, akoby sa zmenil profil
            svet.jadro.strazca(lambda: False, lambda: True)
        assert time.monotonic() - zaciatok < 5
    finally:
        pusti.set()


class Prerusene:
    """Spojenie, ktorému sa raz stratí odpoveď na potvrdenie transakcie: zmena v databáze je, výsledok nie."""

    def __init__(self, conn):
        self.conn, self.prerus = conn, False

    def __getattr__(self, meno):
        return getattr(self.conn, meno)

    def commit(self):
        self.conn.commit()
        if self.prerus:
            self.prerus = False
            raise ConnectionError("spojenie sa prerušilo")

    def rollback(self):
        with contextlib.suppress(Exception):            # potvrdenú transakciu už niet čím vrátiť
            self.conn.rollback()

    def close(self):
        """Databáza skúšky ostáva otvorená, server sa k nej pripojí znova."""


def test_stratena_odpoved_na_vydanie_vrati_vydany_kod_aj_pri_poslednom_povolenom(svet, monkeypatch):
    jana = svet.telefon("Jana")
    for _ in range(app.VYDANYCH - 1):
        kod(vydaj(jana))
    spojenie = Prerusene(svet.mozog.db.conn)
    monkeypatch.setattr(svet.jadro, "sklad", app.Sklad(lambda: kanal.Ulozisko(spojenie)))
    assert potvrd(jana).kod == 200
    spojenie.prerus = True
    o = jana.post("/app/pozvanka")
    assert o.kod == 200 and not spojenie.prerus, o.telo     # odpoveď sa naozaj stratila a server to zopakoval
    platne = svet.mozog.db.riadky("SELECT odtlacok FROM aplikacia_pozvanky WHERE tvorca=%s AND zrusena IS NULL",
                                  svet.osoba("jana"))
    assert platne == [{"odtlacok": hashlib.sha256(kod(o).encode()).hexdigest()}]
    assert Telefon(svet).pridaj(kod(o)).kod == 200


def test_nepotvrdeny_adresat_ostane_v_poradi(svet, monkeypatch):
    pokusy = []
    povodna = svet.ha.sluzba

    def posli(m):
        if m["domain"] != "script":
            return povodna(m)
        pokusy.append(m["service_data"]["osoby"])
        return {"response": {"prijali": ["jana"] if len(pokusy) == 1 else ["peter"]}}

    monkeypatch.setattr(svet.ha, "sluzba", posli)
    peter = svet.telefon("Peter")
    cakaj(lambda: pokusy and not svet.jadro._oznamuje.locked())
    sql = "SELECT oznamit, prijali FROM aplikacia_zariadenia WHERE id=%s"
    assert svet.mozog.db.jeden(sql, peter.id) == {"oznamit": 1, "prijali": "jana"}
    svet.jadro.oznam_pridane()
    assert pokusy == [["jana", "peter"], ["peter"]]
    assert svet.mozog.db.jeden(sql, peter.id) == {"oznamit": 0, "prijali": None}


def test_registracia_zamyka_listiny_az_do_potvrdenia(svet, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setitem(sys.modules, "pymysql", SimpleNamespace(connect=lambda **kw: svet.mozog.db.conn,
                                                               cursors=SimpleNamespace(DictCursor=dict)))
    db = app.databaza()
    assert db.zamok == "redimo-kanal"
    zamknute, povodna = [], db.zmen

    @contextlib.contextmanager
    def zamkni(meno):
        zamknute.append(meno)
        yield
        zamknute.pop()

    def zapis(sql, *args):
        if "INSERT INTO aplikacia_zariadenia" in sql:
            assert zamknute == ["redimo-kanal"]
        return povodna(sql, *args)

    monkeypatch.setattr(db, "_zamkni", zamkni)
    monkeypatch.setattr(db, "zmen", zapis)
    monkeypatch.setattr(svet.jadro, "sklad", app.Sklad(lambda: db))
    assert svet.telefon("Jana").id
