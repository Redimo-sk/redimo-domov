"""Testy pre jadro/siet/most.py a jadro/siet/sluzba_skupiny.py: skupina má vlastný proces a služba siete jej obsah nevidí.

Domy a falošná sieť sú z test_siet_skupina.py. Služba siete je v skúške vo vlákne, služba skupiny v slučke, zásuvka je pár
spojených zásuviek v pamäti. Skutočná zásuvka so svojimi právami sa skúša len tam, kde ju systém pozná.
"""

import asyncio
import json
import os
import socket
import sqlite3
import stat
from datetime import timedelta

import pytest

import test_siet_sklad as tss
from test_siet_skupina import POKOJ, SCHEMA, Siet, Uzol, archiv, trojica, zalohuj  # noqa: F401
from test_siet_zapis import RA

import kardea_kanal as kanal
from siet import most
from siet import skupina as sk
from siet import sluzba_skupiny as ss
from siet.zapis import ChybaSiete


@pytest.fixture(autouse=True)
def schema(monkeypatch):
    """Služba skupiny číta aj preukazy uzlov, databáza má preto obe schémy ako na stroji."""
    monkeypatch.setattr(tss, "SCHEMA", (RA / "schema" / "003_siet.sql").read_text(encoding="utf-8") + SCHEMA)


class Zasuvka:
    def __init__(self, rozhovor):
        self.rozhovor, self.slucka, self.spojeni = rozhovor, asyncio.get_running_loop(), 0

    def otvor(self):
        self.spojeni += 1
        a, b = socket.socketpair()
        a.settimeout(5)
        b.setblocking(False)

        async def druha_strana():
            await most.obsluz(self.rozhovor, *await asyncio.open_connection(sock=b))
        asyncio.run_coroutine_threadsafe(druha_strana(), self.slucka)
        return a


async def cez_most(m, b, prud):
    """Rozhovor, ktorý vedie služba siete: medzi mostom a druhým domom len prenáša bajty."""
    kroky, dnu = m.rozhovor(b.j.kluc), None

    def dalej():
        try:
            return kroky.send(dnu), None
        except StopIteration as e:
            return None, e.value
    while True:
        von, priebeh = await asyncio.to_thread(dalej)
        if von is None:
            return priebeh
        dnu = b.r.odpovedz(prud[0], von)
        prud += [von, dnu]


# --- most ------------------------------------------------------------------------------------------------------------------


def test_sluzba_siete_prenesie_vymenu_ale_nic_z_nej_neprecita(trojica):
    s, breza, buk, dub = trojica
    breza.j.uloz_vlastne("poplachy", {"p": {"druh": "voda", "kde": "Kúpeľňa", "od": breza.j.cas, "do": None}})
    buk.j.uloz_vlastne("merania", {"sensor.studna": {"nazov": "Hladina studne", "hodnota": "31", "jednotka": None}})
    prud = [breza.j.kluc]

    async def beh():
        z = Zasuvka(breza.r)
        m = most.Most(z.otvor)
        assert await asyncio.to_thread(m.clenovia) == {buk.j.kluc, dub.j.kluc}
        assert await asyncio.to_thread(m.caka_poplach) is True
        priebeh = await cez_most(m, buk, prud)                              # volá breza
        assert priebeh.zhoda and [k.telo["kde"] for k in buk.j.kopie(polozka="poplachy")] == ["Kúpeľňa"]
        kroky, dnu = dub.r.rozhovor(breza.j.kluc), None                     # volajú breze
        while True:
            try:
                von = kroky.send(dnu)
            except StopIteration:
                break
            dnu = await asyncio.to_thread(m.odpovedz, dub.j.kluc, von)
            prud.extend((von, dnu))
        assert not await asyncio.to_thread(m.caka_poplach)
        assert await asyncio.to_thread(m.odpovedz, s.uzol("cudzi").j.kluc, b"\x02" + b"x" * 90) is None
        return z.spojeni
    assert asyncio.run(beh()) > 5
    assert breza.j.kopie(polozka="merania") and dub.j.kopie(polozka="poplachy")
    vsetko = b"".join(prud[1:])
    for slovo in ("Kúpeľňa", "studne", "poplachy", "Dom breza", breza.dom.cislo, breza.j.skupina().cislo):
        assert slovo.encode("utf-8") not in vsetko, slovo


def test_dom_bez_skupiny_a_zaseknuta_sluzba_siet_nezdrzia():
    def nebezi():
        raise FileNotFoundError(most.ZASUVKA)
    m = most.Most(nebezi)
    assert m.clenovia() == set() and m.odpovedz("x", b"y") is None and m.caka_poplach() is False
    with pytest.raises(StopIteration) as e:
        next(m.rozhovor("x"))
    assert not e.value.value.zhoda

    cas, zasuvky = [1000.0], []

    def mlci():
        zasuvky.append(socket.socketpair())
        zasuvky[-1][0].settimeout(0.05)
        return zasuvky[-1][0]
    m = most.Most(mlci, lambda: cas[0])
    assert m.odpovedz("x", b"y") is None and m.clenovia() == set() and m.odpovedz("x", b"y") is None
    assert len(zasuvky) == 1                                                # minútu sa jej už nikto nepýta
    cas[0] += most.PAUZA
    assert m.odpovedz("x", b"y") is None and len(zasuvky) == 2
    zasuvky.append(socket.socketpair())
    zasuvky[-1][1].sendall((most.MAX_SPRAVA + 1).to_bytes(4, "big"))         # nezmyselná dĺžka nezaplní pamäť
    with pytest.raises(ConnectionError):
        most._citaj(zasuvky[-1][0])
    for z in zasuvky:
        z[0].close(), z[1].close()


def test_poplach_zavola_hned_a_raz():
    volania, stavy = [], [False, True, True, False, True]

    class Skupina:
        def caka_poplach(self):
            return stavy.pop(0) if stavy else False

    async def beh():
        u = asyncio.create_task(most.sleduj_prednost(Skupina(), lambda: volania.append(1), 0))
        while stavy:
            await asyncio.sleep(0)
        u.cancel()
    asyncio.run(beh())
    assert volania == [1, 1]


def test_chyba_databazy_neprezradi_obsah(capsys):
    class Rozhovor:
        def odpovedz(self, kto, bajty):
            raise RuntimeError("Kúpeľňa")

    async def beh():
        return await asyncio.to_thread(most.Most(Zasuvka(Rozhovor()).otvor).odpovedz, "x", b"y")
    assert asyncio.run(beh()) is None
    chyba = capsys.readouterr().err
    assert "RuntimeError" in chyba and "Kúpeľňa" not in chyba


LINUX = pytest.mark.skipif(not hasattr(socket, "AF_UNIX") or os.name != "posix", reason="systém nepozná miestne zásuvky")


@LINUX
def test_skutocnu_zasuvku_otvori_len_sluzba_siete(tmp_path, monkeypatch, trojica):
    s, breza, buk, dub = trojica
    cesta = tmp_path / "most.sock"
    monkeypatch.setattr(most, "SKUPINA_SIETE", os.getgid())
    monkeypatch.setattr(most, "ZASUVKA", str(cesta))

    async def beh():
        server = await most.pocuvaj(breza.r, str(cesta))
        prava = stat.S_IMODE(cesta.stat().st_mode)
        clenovia = await asyncio.to_thread(most.Most().clenovia)
        server.close()
        return prava, clenovia
    assert asyncio.run(beh()) == (0o660, {buk.j.kluc, dub.j.kluc})


# --- služba skupiny ------------------------------------------------------------------------------------------------------------


def sluzba(u: Uzol, tmp_path, token="t", **kw):
    u.j.nastav("uzol", u.j.uzol)                    # preukaz v skúške nie je, kód uzla má dom vlastný
    (tmp_path / "profil").mkdir(exist_ok=True)
    return ss.Sluzba(u.j, u.j, token, cesta_stavu=tmp_path / "stav.json", profil=tmp_path / "profil", **kw)


def stav(tmp_path) -> dict:
    return json.loads((tmp_path / "stav.json").read_text(encoding="utf-8"))


def test_stav_sluzby_povie_poplach_a_zalohu_bez_udajov(trojica, tmp_path, capsys):
    s, breza, buk, dub = trojica
    (tmp_path / "profil").mkdir()
    (tmp_path / "profil" / "domacnost.json").write_text("{}")
    x = sluzba(breza, tmp_path, domaca=lambda j, token: breza.d)
    assert x.minuta() is True
    prvy = stav(tmp_path)
    assert prvy["tep"] == prvy["zber"] == breza.j.cas and prvy["zaloha"] is None and prvy["zaloha_od"] < breza.j.cas
    s.teraz += timedelta(minutes=1)
    od = breza.j.cas
    breza.udaje["poplachy"] = {"p": {"druh": "dym", "kde": "Povala", "od": od, "do": None}}
    s.bez_spojenia |= {"buk", "dub"}
    for _ in range(3):
        x.minuta()
        s.kolo()
        s.teraz += timedelta(minutes=1)
    assert stav(tmp_path)["poplach_od"] == od and "Povala" not in (tmp_path / "stav.json").read_text(encoding="utf-8")
    s.bez_spojenia.clear()
    breza.d.zdroje["stav"] = lambda: 1 / 0
    capsys.readouterr()
    x.minuta(), x.minuta()
    assert capsys.readouterr().err == "Skupina, stav: ZeroDivisionError\n" and stav(tmp_path)["zber"] < breza.j.cas
    zalohuj(breza, tmp_path, archiv())
    s.kolo()
    x.minuta()
    dnes = stav(tmp_path)
    assert dnes["poplach_od"] is None and dnes["zaloha"] == breza.j.cas


def test_sluzba_skonci_sama_az_ked_sa_so_skupinou_rozluci(trojica, tmp_path):
    s, breza, buk, dub = trojica
    x = sluzba(dub, tmp_path)
    dub.zmen("skupina", skupina=None)
    s.bez_spojenia.add("dub")
    s.kolo()
    assert x.minuta() is True                                               # ostatní o odchode ešte nevedia
    s.bez_spojenia.clear()
    s.kolo()
    assert x.minuta() is False

    class Server:
        zavrety = False

        def close(self):
            self.zavrety = True
    server = Server()

    async def pocuvaj(rozhovor):
        return server
    x.minuta = lambda: False
    asyncio.run(x.bez(pocuvaj))
    assert server.zavrety


@LINUX
def test_cela_sluzba_na_skutocnej_zasuvke(tmp_path, monkeypatch):
    """Výmena v slučke, domáca polovica vo vlákne s druhým spojením, strážca systemd aj koniec, keď dom zo skupiny odíde."""
    otvor, tabulky = sqlite3.connect, tss.schema_pre_sqlite
    monkeypatch.setattr(tss.sqlite3, "connect",
                        lambda *a, **kw: otvor(tmp_path / "db", isolation_level=None, check_same_thread=False))
    s = Siet()
    breza = s.uzol("breza")
    breza.zmen("skupina", skupina="nova")
    breza.j.nastav("uzol", breza.j.uzol)
    monkeypatch.setattr(tss, "schema_pre_sqlite", lambda: ())
    dom = sk.Jadro(kanal.Ulozisko(tss.Sqlite()), breza.semienko, breza.j.uzol, teraz=lambda: s.teraz)
    monkeypatch.setattr(tss, "schema_pre_sqlite", tabulky)
    for meno, hodnota in (("SKUPINA_SIETE", os.getgid()), ("ZASUVKA", str(tmp_path / "most.sock"))):
        monkeypatch.setattr(most, meno, hodnota)
    monkeypatch.setattr(ss, "MINUTA", 0.05)
    strazca = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    strazca.bind(str(tmp_path / "notify"))
    strazca.settimeout(5)
    monkeypatch.setenv("NOTIFY_SOCKET", str(tmp_path / "notify"))
    x = ss.Sluzba(breza.j, dom, "t", cesta_stavu=tmp_path / "stav.json", profil=tmp_path / "nie je")

    async def beh():
        u = asyncio.create_task(x.bez(lambda r: most.pocuvaj(r, most.ZASUVKA)))
        assert await asyncio.to_thread(strazca.recv, 100) == b"WATCHDOG=1"
        assert await asyncio.to_thread(most.Most().caka_poplach) is False and not u.done()
        breza.zmen("skupina", skupina=None)
        await asyncio.wait_for(u, 10)                                       # nikoho iného v skupine niet, nemá sa s kým lúčiť
    asyncio.run(beh())
    strazca.close()
    assert stav(tmp_path)["tep"] == breza.j.cas and most.Most().clenovia() == set()


def test_pocitac_pred_obnovou_stiahne_zalohu_aj_bez_profilu(trojica, tmp_path, monkeypatch):
    s, breza, buk, dub = trojica
    monkeypatch.setattr(sk, "KUSOK", 1000)
    zalohuj(breza, tmp_path, archiv())
    s.minuty(2)
    del s.uzly["breza"]
    novy = s.uzol("novy", dom=False)
    x = sluzba(novy, tmp_path, domaca=lambda *a: pytest.fail("profil ešte nie je"))
    assert x.minuta() is False                                              # nikto nič nezačal, nemá prečo bežať
    riadky = sk.prikaz(buk.j, "vydaj-zalohu", "Dom breza")[1]
    assert "celý text QR kódu" in riadky[1]                                 # krátky kód nový počítač nemá podľa čoho nájsť
    sk.prikaz(novy.j, "obnov", vstup=riadky[-1].removeprefix("Text QR kódu: "))
    assert x.minuta() is True and sk.vety_stavu(novy.j) == ["Kód je zadaný, druhý dom sa ešte neozval."]
    s.kolo()
    assert x.minuta() is True and "skupina obnov dokonci" in sk.vety_stavu(novy.j)[-1]
    novy.db.zmen("UPDATE skupina_zalohy SET stav='prichadza', hotovo=2, kuskov=8")
    assert sk.vety_stavu(novy.j)[-1] == "Sťahuje sa záloha, hotových 25 %."


def test_zmena_profilu_nezabudne_kto_mlci(trojica, tmp_path):
    s, breza, *_ = trojica
    subor = tmp_path / "profil" / "domacnost.json"
    subor.parent.mkdir()
    subor.write_text("{}")
    nove = []

    def domaca(j, token):
        assert token == "t" and subor.read_text() == "{}"
        nove.append(sk.Domaca(j, zdroje={"stav": lambda: {"dom": {**POKOJ, "nedostupnych": len(nove)}}}, napis=breza._napis,
                              povedz=breza._povedz, vykonaj=breza._vykonaj))
        return nove[-1]
    x = sluzba(breza, tmp_path, domaca=domaca)
    x.minuta()
    x.minuta()
    pamat = nove[0]._od
    os.utime(subor, ns=(1, 1))
    s.teraz += timedelta(minutes=1)
    x.minuta()
    assert len(nove) == 2 and x._doma is nove[0] and nove[0]._od == pamat and nove[0].zdroje is nove[1].zdroje
    subor.write_text("{")                                                   # rozrobený profil zber ani stráž nezastaví
    s.teraz += timedelta(minutes=1)
    x.minuta()
    assert len(nove) == 2 and nove[0]._tik == s.teraz
    subor.unlink()
    assert x.minuta() is True and stav(tmp_path)["tep"] == breza.j.cas
    subor.write_text("{}")
    breza.zmen("umiestnenie", uzol="uzol-bcdfghjklm", adresa=breza.dom.adresa)
    breza.d.tik = nove[0].tik = lambda: pytest.fail("domácnosť už beží inde, tu sa nezbiera ani nestráži")
    assert x.minuta() is True
    assert sluzba(breza, tmp_path, ss.BEZ_TOKENU, domaca=domaca).minuta() is True and len(nove) == 2


def test_kluce_podava_len_systemd(tmp_path, monkeypatch, capsys):
    for m in ss.KREDENCIALY:
        (tmp_path / m).write_text(f"hodnota-{m}\n", encoding="ascii")
    assert ss.kredencialy({"CREDENTIALS_DIRECTORY": str(tmp_path)}) == {m: f"hodnota-{m}" for m in ss.KREDENCIALY}
    (tmp_path / "ulozenie").unlink()
    for prostredie in ({}, {"CREDENTIALS_DIRECTORY": str(tmp_path)}):
        with pytest.raises(ChybaSiete) as e:
            ss.kredencialy(prostredie)
        assert "hodnota" not in str(e.value)
    monkeypatch.delenv("CREDENTIALS_DIRECTORY", raising=False)
    assert ss.main([]) == 2 and ss.main(["sluzba"]) == 1 and "krok 14-siet" in capsys.readouterr().err
    ss.ohlas_sa({})                                                         # mimo systemd nemá komu
