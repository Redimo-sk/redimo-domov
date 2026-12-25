"""Celá cesta otázky: z domu cez Redimo ID k podpore, cez človeka späť domov, aj s výpadkom každej strany.

Dom píše do svojej databázy. Raz je to SQLite, raz skutočná MariaDB so skutočnou schémou; tam, kde MariaDB nie je, sa táto
polovica vynechá. Podpora beží nad vlastným skladom. Redimo ID je falošné, prihlásenie však kontroluje naozaj. Bez siete,
čas posúva test.
"""

import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.parse
import uuid
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

import test_podpora as tp
from test_podpora import A, B, PARY, PODPORA, RA, RADA, kk, pp, proto

PODPORA_PROGRAM = pp.Podpora                 # príkazy človeka si test púšťa ako iný proces, trieda sa vtedy nahradí
TELEFON = "0905 " + "123 456"


# --- Redimo ID s prihlásením ---------------------------------------------------------------------------


class Portal(tp.RedimoID):
    """K falošnému Redimo ID pridá prihlásenie: token dostane len ten, kto podpíše tvrdenie zaregistrovaným kľúčom."""

    def __init__(self, svet):
        super().__init__(svet)
        self.prihlasovacie, self.tokeny, self.pouzite, self.nejde = {}, {}, set(), False

    def http(self, metoda, url, data, hlavicky):
        if self.nejde:
            raise kk.ChybaKanala("nedostupne", "ConnectionRefusedError")
        if url == kk.ADRESA_PRIHLASENIA:
            return self._prihlas(dict(urllib.parse.parse_qsl(data.decode("ascii"))))
        assert url.startswith(kk.ADRESA_API + "/")
        kto, koniec = self.tokeny.get(hlavicky["Authorization"].removeprefix("Bearer "), (None, None))
        if kto is None or kto not in self.prihlasovacie or self.svet.cas >= koniec:
            return 401, b'{"error": "invalid_token"}'
        return self.volaj(kto, metoda, url.removeprefix(kk.ADRESA_API), data)

    def _sprava(self, kto, o):
        if o["kid"] != PARY[kto].kid:        # denné overenie poslednej správy ešte nesie podpis zrušeným kľúčom
            return self._chyba(422, "key_invalid")
        return super()._sprava(kto, o)

    def _prihlas(self, q):
        import base64

        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

        def cast(x):
            return base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))
        hlavicka, telo, podpis = q["client_assertion"].split(".")
        polia, r_s = json.loads(cast(telo)), cast(podpis)
        assert polia["iss"] == polia["sub"] == q["client_id"] and polia["aud"] == proto.AUD_PRIHLASENIA
        assert polia["exp"] - polia["iat"] == 60 and polia["jti"] not in self.pouzite
        self.pouzite.add(polia["jti"])
        par = self.prihlasovacie.get(q["client_id"])
        try:
            if par is None or json.loads(cast(hlavicka))["kid"] != par.kid:
                raise InvalidSignature
            par.privatny.public_key().verify(encode_dss_signature(int.from_bytes(r_s[:32], "big"), int.from_bytes(r_s[32:], "big")),
                                             f"{hlavicka}.{telo}".encode(), ec.ECDSA(hashes.SHA256()))
        except InvalidSignature:
            return 401, b'{"error": "invalid_client"}'
        token = uuid.uuid4().hex
        self.tokeny[token] = q["client_id"], self.svet.cas + timedelta(seconds=300)
        return 200, json.dumps({"access_token": token, "expires_in": 300}).encode()


# --- databáza domu ----------------------------------------------------------------------------------------


class Server:
    """Dočasná MariaDB. Počúva len na vlastnom sokete, cesta k nemu musí byť krátka."""

    def __init__(self):
        self.d, self.proces, self.pocet = tempfile.mkdtemp(prefix="rdcesta"), None, 0
        self.soket = f"{self.d}/s"

    def spusti(self):
        self.proces = subprocess.Popen(
            ["mariadbd", "--no-defaults", f"--datadir={self.d}/data", f"--socket={self.soket}", "--skip-networking",
             "--innodb-buffer-pool-size=32M", "--innodb-log-file-size=8M"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            if self.sql("SELECT 1", "mysql").returncode == 0:
                return
            time.sleep(0.5)
        raise RuntimeError("MariaDB sa nespustila")

    def zabi(self):
        self.proces.kill()
        self.proces.wait(30)

    def sql(self, text, databaza):
        return subprocess.run(["mariadb", "--no-defaults", f"--socket={self.soket}", "-u", "root", databaza], input=text,
                              capture_output=True, text=True, encoding="utf-8", timeout=60)

    def nova_databaza(self):
        self.pocet += 1
        meno = f"dom{self.pocet}"
        assert self.sql(f"CREATE DATABASE {meno}", "mysql").returncode == 0
        for subor in ("001_zaklad.sql", "002_kanal.sql", "005_balik.sql"):
            r = self.sql((RA / "schema" / subor).read_text(encoding="utf-8"), meno)
            assert r.returncode == 0, r.stderr
        return meno


@pytest.fixture(scope="module")
def server():
    pytest.importorskip("pymysql", reason="chýba python3-pymysql")
    if not shutil.which("mariadbd") or not shutil.which("mariadb-install-db"):
        pytest.skip("MariaDB tu nie je")
    s = Server()
    try:
        subprocess.run(["mariadb-install-db", "--no-defaults", f"--datadir={s.d}/data", "--auth-root-authentication-method=normal",
                        "--skip-test-db"], check=True, capture_output=True, timeout=120)
        s.spusti()
        yield s
    finally:
        if s.proces:
            s.zabi()
        shutil.rmtree(s.d, ignore_errors=True)


def pripoj_mariadb(server, monkeypatch):
    """Dom sa pripája presne ako v prevádzke, len na iný soket a databázu."""
    import pymysql
    skutocne, databaza = pymysql.connect, server.nova_databaza()
    monkeypatch.setattr(pymysql, "connect", lambda **k: skutocne(**{**k, "unix_socket": server.soket, "database": databaza}))
    return kk._mariadb


def pripoj_sqlite(tmp_path):
    def pripoj():
        db = pp.Sklad(tmp_path / "dom.db")
        db.conn.executescript("CREATE TABLE IF NOT EXISTS hlasenia (id INTEGER PRIMARY KEY, text TEXT, kde TEXT, hlas TEXT);"
                              "CREATE TABLE IF NOT EXISTS udalosti (typ TEXT, popis TEXT, zavaznost TEXT, zdroj TEXT);")
        return db
    return pripoj


# --- svet ---------------------------------------------------------------------------------------------------


class Cesta(tp.Svet):
    def __init__(self, tmp_path, monkeypatch, pripoj):
        monkeypatch.setattr(tp, "RedimoID", Portal)
        self.pripoj, self.prihlasovacie = pripoj, {k: proto.novy_par_prihlasovaci() for k in (PODPORA, A)}
        super().__init__(tmp_path)
        self.redimo.prihlasovacie.update(self.prihlasovacie)
        self.pridaj(A)

    def spojenie(self, kto, upozorni):
        spoj = kk.Spojenie()
        spoj.posli = lambda *a: self.redimo.http(*a)
        spoj.prihlasenie = kk.Prihlasenie(kto, self.prihlasovacie[kto], spoj.posli, lambda: self.cas, upozorni)
        return spoj

    def pridaj(self, kod):
        self.redimo.otvorene[kod] = True
        self.restart(kod)

    def restart(self, kto):
        """Nový proces: v pamäti nezostane nič, len to, čo je v databáze."""
        if kto == PODPORA:
            return self.spusti()
        db = self.pripoj()
        self.domy[kto] = kk.Kanal(
            db, self.spojenie(kto, lambda: self.domy[kto].upozorni("prihlasenie", kk.T_PRIHLASENIE)), PARY[kto],
            {p.kid: p.jwk for p in (PARY[PODPORA], PARY["nahradny"])}, kk.Nastavenie(kto), cesta_stop=self.tmp / "nie",
            teraz=lambda: self.cas)

    def spusti(self):
        if self.podpora:
            self.podpora.zavri()
        spoj = self.spojenie(PODPORA, lambda: self.podpora.upozorni("prihlasenie", kk.T_PRIHLASENIE))
        self.podpora = PODPORA_PROGRAM(spoj, tp.PARY[PODPORA], sklad=self.sklad, kopia=self.kopia, pravidla=self.pravidla,
                                       cesta_stop=self.tmp / "STOP", teraz=lambda: self.cas)

    def krok(self, kolko=1, sekundy=31, bez=None):
        for _ in range(kolko):
            self.cas += timedelta(seconds=sekundy)
            if bez != PODPORA:
                self.podpora.cyklus()
            for kod, dom in self.domy.items():
                if bez != kod:
                    dom.cyklus()

    def vypadok(self, kto):
        """Strana je trištvrte hodiny preč a potom sa vráti, naša ako nový proces."""
        self.redimo.nejde = kto == "Redimo ID"
        self.krok(3, 901, bez=kto)
        self.redimo.nejde = False
        if kto != "Redimo ID":
            self.restart(kto)

    def hlasenia(self):
        return [r["text"] for r in self.domy[A].db.riadky("SELECT text FROM hlasenia")]

    def podvrhni(self, obalka, komu):
        """Redimo ID doručí obálku, ktorú odosielateľ takto neposlal. Vráti, ako ju príjemca odmietol."""
        self.redimo.stav["spravy"]["zla"] = {"obalka": obalka, "stav": "caka", "dovod": None, "komu": komu, "od": obalka["from"]}
        self.krok(2)
        return self.redimo.stav["spravy"].pop("zla")["dovod"]


@pytest.fixture(params=["SQLite", "MariaDB"])
def pripoj(request, tmp_path, monkeypatch):
    if request.param == "SQLite":
        return pripoj_sqlite(tmp_path)
    return pripoj_mariadb(request.getfixturevalue("server"), monkeypatch)


@pytest.fixture
def svet(tmp_path, monkeypatch, pripoj):
    s = Cesta(tmp_path, monkeypatch, pripoj)
    yield s
    s.podpora.zavri()
    assert s.redimo.porusenia == []


@pytest.fixture
def prikaz(monkeypatch, capsys):
    """Príkaz človeka alebo agenta ako samostatný proces nad tým istým skladom. Vráti (kód, výstup)."""
    def spusti(svet, *argv, vstup=None, terminal=True, editor=None, odoslat=True):
        def otvor():
            return PODPORA_PROGRAM(sklad=svet.sklad, kopia=svet.kopia, pravidla=svet.pravidla, cesta_stop=svet.tmp / "STOP",
                                   teraz=lambda: svet.cas)
        with monkeypatch.context() as m:
            m.setattr(pp, "Podpora", otvor)
            m.setattr(sys, "stdin", SimpleNamespace(buffer=SimpleNamespace(read=lambda n: vstup), isatty=lambda: terminal))
            m.setattr(sys.stdout, "isatty", lambda: terminal, raising=False)
            m.setattr("builtins.input", lambda otazka: "nie" if "Odoslať" in otazka and not odoslat else "áno")
            svet.prines_kluce(m)
            if editor is not None:           # skutočný program, dostane cestu k súboru
                skript = svet.tmp / "editor.py"
                skript.write_text("import pathlib, sys\nc = pathlib.Path(sys.argv[1])\nt = c.read_text('utf-8')\n"
                                  f"{editor}\nc.write_text(t, 'utf-8')\n", encoding="utf-8")
                m.setenv("EDITOR", f"{Path(sys.executable).as_posix()} {skript.as_posix()}")
            kod = pp.main(list(argv))
        v = capsys.readouterr()
        return kod, v.out + v.err
    return spusti


# --- celá cesta ------------------------------------------------------------------------------------------------


def test_otazka_z_domu_az_po_precitanu_odpoved(svet, prikaz):
    with pytest.raises(kk.ChybaKanala) as e:                       # osobný údaj zadrží už dom
        svet.otazka(text=f"Hlas mlčí, volajte {TELEFON}.")
    assert e.value.druh == "telefon"
    svet.domy[A].skontroluj_udaje = lambda telo: None              # a keby jeho kontrola zlyhala, zadrží ho podpora
    id = svet.otazka(text=f"Hlas mlčí.\nVolajte {TELEFON}")
    svet.krok(2)
    kod, zoznam = prikaz(svet, "otazky")
    assert kod == 0 and id in zoznam and pp.BEZ_AGENTA in zoznam and "obmedzene, modul hlas, kód k08.cas_vyprsal" in zoznam

    kod, udaj = prikaz(svet, "dalsia", terminal=False)
    assert json.loads(udaj)["otazka"] == id and "[riadok vynechaný: telefon]" in udaj
    assert "čaká na agenta" in prikaz(svet, "otazky")[1]
    vstup = json.dumps({"otazky": [id], "stav": "treba_viac", "navod": None, "verzia": None, "text": RADA}).encode()
    kod, out = prikaz(svet, "navrh", vstup=vstup, terminal=False)
    navrh = out.split()[-1]
    svet.krok(2)
    assert f"návrh čaká na človeka {navrh[:12]}" in prikaz(svet, "otazky")[1] and svet.od_podpory() == []

    # Človek návrh prepíše. Prvý pokus nesie telefón, program ho odmietne a napísané mu vráti do editora.
    kod, out = prikaz(svet, "uprav", navrh[:12], odoslat=False, editor=(
        f"t = t.replace('{TELEFON}', 'podpore') if '{TELEFON}' in t else "
        f"t.replace('treba_viac\\n', 'vyriesene\\n', 1).rstrip() + '\\nInak napíšte {TELEFON}.\\n'"))
    assert kod == 1 and "telefon (pole text)" in out and TELEFON not in out
    novy = out.split()[-1]
    svet.krok(2)
    assert svet.od_podpory() == [] and prikaz(svet, "schval", navrh)[0] == 1        # pôvodné znenie už neplatí
    assert RADA + "\n| Inak napíšte podpore." in prikaz(svet, "ukaz", novy)[1]
    assert prikaz(svet, "schval", novy, terminal=False)[0] == 2                      # bez človeka nič neodíde
    svet.krok(2)
    assert svet.od_podpory() == [] and prikaz(svet, "schval", novy)[0] == 0
    svet.krok(2)

    odpoved = RADA + "\nInak napíšte podpore."
    assert svet.odpovede() == [(id, odpoved)] and svet.hlasenia() == [kk.T_ODPOVED]   # doma: uložená, ohlásená, čitateľná
    assert svet.od_podpory()[0]["body"]["result"]["stav"] == "vyriesene"
    assert svet.stavy() == {id: "hotova"} and prikaz(svet, "otazky") == (0, "Žiadna otázka nečaká.\n")
    assert prikaz(svet, "stav")[0] == 0
    assert svet.na_disku(TELEFON) == []


@pytest.mark.parametrize("kto", ["Redimo ID", PODPORA, A])
def test_vypadok_strany_uprostred_nic_nestrati_ani_nezopakuje(svet, kto):
    id = svet.otazka()
    svet.vypadok(kto)                                              # otázka je na ceste
    svet.krok(3, 901)
    assert svet.stavy() == {id: "caka"}
    odtlacok = svet.navrh(id)
    svet.vypadok(kto)                                              # návrh čaká na človeka
    svet.krok(1, 901)
    svet.schval(odtlacok)
    svet.vypadok(kto)                                              # schválená odpoveď je na ceste
    svet.krok(3, 901)
    assert svet.odpovede() == [(id, RADA)] and svet.stavy() == {id: "hotova"}
    for sprava in svet.redimo.stav["spravy"].values():             # Redimo ID doručí všetko ešte raz
        sprava["stav"] = "caka"
    svet.vypadok(kto)
    svet.krok(3, 901)
    assert {s["stav"] for s in svet.redimo.stav["spravy"].values()} == {"delivered"}
    assert svet.odpovede() == [(id, RADA)] and len(svet.od_podpory()) == 1 and svet.stavy() == {id: "hotova"}
    assert svet.hlasenia().count(kk.T_ODPOVED) == 1 and svet.upozornenia() == []


@pytest.mark.parametrize("cesta", ["/threads", "/messages", "/receipts"])
def test_strata_odpovede_servera_v_dome_spravu_nezdvoji(svet, cesta):
    svet.redimo.strat = (A, cesta)
    id = svet.otazka()
    svet.krok(3, 60)
    svet.restart(A)
    svet.krok(3, 60)
    svet.odpovedz(id)
    svet.krok(5, 60)
    assert svet.redimo.strat is None and svet.odpovede() == [(id, RADA)] and svet.stavy() == {id: "hotova"}
    assert len(svet.redimo.stav["spravy"]) == 2 and svet.hlasenia().count(kk.T_ODPOVED) == 1


def test_sprava_so_zlym_podpisom_sa_odmietne_na_oboch_koncoch(svet):
    id = svet.otazka()
    svet.krok(2)
    otazka = svet.redimo.stav["spravy"][id]["obalka"]
    ine = {**otazka["body"], "text": "Podvrhnutý text."}
    assert svet.podvrhni({**otazka, "id": str(uuid.uuid4()), "seq": 2}, PODPORA) == "signature"
    assert svet.podvrhni({**otazka, "body": ine}, PODPORA) == "body_hash"
    assert svet.stavy() == {id: "caka"} and svet.na_disku("Podvrhnutý") == []
    svet.odpovedz(id)
    svet.krok(2)
    odpoved, = svet.od_podpory()
    podvrh = {k: v for k, v in odpoved.items() if k not in ("v", "human", "kid", "body_sha256", "sig")}
    podvrh = proto.zabal({**podvrh, "id": str(uuid.uuid4()), "seq": 2, "body": {**odpoved["body"], "text": "Pošlite heslo."}}, PARY[B])
    assert svet.podvrhni({**podvrh, "kid": PARY[PODPORA].kid}, A) == "signature"     # hlási sa k podpore, podpísal ju iný
    assert svet.odpovede() == [(id, RADA)] and svet.stavy() == {id: "hotova"}


def test_zruseny_podpisovy_kluc_domu_a_podpory(svet, monkeypatch):
    id = svet.otazka()
    svet.krok(2)
    svet.odpovedz(id)
    svet.redimo.zneplatnene = {PARY[PODPORA].kid}                  # ukradnutý kľúč podpory, náhradný je už aktívny
    svet.restart(A)
    svet.krok(2)
    assert svet.odpovede() == [] and [s["dovod"] for s in svet.redimo.stav["spravy"].values()] == [None, "unknown_key"]
    monkeypatch.setitem(tp.PARY, PODPORA, PARY["nahradny"])
    svet.restart(PODPORA)
    druha = svet.otazka(kod="k08.ine")
    svet.krok(3)
    svet.odpovedz(druha)
    svet.krok(3)
    assert svet.odpovede() == [(druha, RADA)]
    svet.redimo.zneplatnene = {PARY[A].kid}
    svet.restart(PODPORA)
    treti = svet.otazka(kod="k08.tri")
    svet.krok(3)
    assert svet.redimo.stav["spravy"][treti]["dovod"] == "unknown_key" and treti not in svet.stavy()
    assert pp.T_KLUC_ZNEUZITY in svet.upozornenia()


def test_brana_sa_pripoji_do_piatich_minut_po_zaregistrovani(svet):
    del svet.redimo.prihlasovacie[PODPORA]                         # služba beží skôr, než ju Redimo ID pozná
    id = svet.otazka()
    svet.krok(40, 151)
    assert PODPORA not in {kto for kto, *_ in svet.redimo.volania}
    svet.redimo.prihlasovacie[PODPORA] = svet.prihlasovacie[PODPORA]
    svet.krok(10, 31)
    assert svet.stavy() == {id: "caka"} and svet.upozornenia() == []


@pytest.mark.parametrize("kto", [PODPORA, A])
def test_zruseny_prihlasovaci_kluc_spravy_len_pozdrzi(svet, prikaz, kto):
    id = svet.otazka()
    svet.krok(2)
    svet.odpovedz(id)
    del svet.redimo.prihlasovacie[kto]
    svet.krok(8, 901)
    assert svet.odpovede() == []
    if kto == PODPORA:
        kod, out = prikaz(svet, "stav")
        assert kod == 1 and pp.TEXTY[kk.T_PRIHLASENIE] in out
    else:
        assert svet.hlasenia() == [kk.T_PRIHLASENIE]
    svet.prihlasovacie[kto] = svet.redimo.prihlasovacie[kto] = proto.novy_par_prihlasovaci()
    svet.restart(kto)
    svet.krok(3, 901)
    assert svet.odpovede() == [(id, RADA)] and len(svet.od_podpory()) == 1 and svet.upozornenia() == []


def test_pad_databazy_domu_uprostred_prijatia(tmp_path, monkeypatch, server):
    """Len so skutočnou MariaDB: server padne, kým odpoveď čaká, a dom ju po návrate dostane práve raz."""
    svet = Cesta(tmp_path, monkeypatch, pripoj_mariadb(server, monkeypatch))
    id = svet.otazka()
    svet.krok(2)
    svet.odpovedz(id)
    svet.krok(2, bez=A)
    server.zabi()
    with pytest.raises(Exception):                                 # služba skončí a systemd ju spustí znova
        svet.domy[A].cyklus()
    server.spusti()
    svet.restart(A)
    svet.krok(2)
    assert svet.odpovede() == [(id, RADA)] and svet.stavy() == {id: "hotova"} and svet.redimo.porusenia == []
    svet.podpora.zavri()


def test_sluzba_pocka_na_kluce_a_ich_vymenu_si_vsimne(tmp_path, monkeypatch, capsys):
    """Správca ich po štarte stroja prinesie neskôr a po častiach. Dovtedy služba s nikým nehovorí, výmenu zvládne sama."""
    svet = Cesta(tmp_path, monkeypatch, pripoj_sqlite(tmp_path))
    svet.podpora.zavri()
    monkeypatch.setattr(kk.Spojenie, "posli", lambda self, *a: svet.redimo.http(*a))
    monkeypatch.setattr(pp, "STAV", tmp_path / "stav.json")
    monkeypatch.setattr(pp, "Podpora", lambda *a: PODPORA_PROGRAM(
        *a, sklad=svet.sklad, kopia=svet.kopia, pravidla=svet.pravidla, cesta_stop=svet.tmp / "STOP", teraz=lambda: svet.cas))
    monkeypatch.setattr(tp, "PRIHLASENIE", svet.prihlasovacie[PODPORA])
    svet.prines_kluce(monkeypatch)
    podpis, prihlasenie = pp.KLUCE / "podpis.pem", pp.KLUCE / "prihlasenie.pem"
    dobry, prihlasovaci, hlavny_par = podpis.read_bytes(), prihlasenie.read_bytes(), PARY[PODPORA]
    podpis.unlink(), prihlasenie.unlink()
    idcka, stavy, von = [svet.otazka()], [], []

    def odpovedz():                                                # príkaz človeka je iný proces
        svet.podpora = pp.Podpora()
        svet.odpovedz(idcka[-1])
        svet.podpora.zavri()

    def vymen():                                                   # hlavný bol zneužitý, Redimo ID pozná už len náhradný
        monkeypatch.setitem(tp.PARY, PODPORA, PARY["nahradny"])
        podpis.write_bytes(tp.pem(PARY["nahradny"]))
        idcka.append(svet.otazka(kod="k08.ine"))

    def nic():
        pass
    kroky = iter([
        lambda: podpis.write_bytes(dobry), lambda: prihlasenie.write_bytes(prihlasovaci[:90]),       # zapísaný spolovice
        lambda: prihlasenie.write_bytes(dobry),                                                      # iný druh kľúča
        lambda: (prihlasenie.write_bytes(prihlasovaci), podpis.write_bytes(tp.pem(PARY[B]))),        # vydanie ho nepozná
        lambda: podpis.write_bytes(dobry), podpis.unlink, odpovedz, nic, nic, vymen, nic, nic, odpovedz, nic, nic])

    def spi(kolko):
        spojenia = [kto for kto, *_ in svet.redimo.volania] + [kto for kto, _ in svet.redimo.tokeny.values()]
        stavy.append((PODPORA in spojenia, json.loads(pp.STAV.read_text(encoding="utf-8"))["poruchy"]))
        von.append(capsys.readouterr().err)
        svet.cas += timedelta(seconds=kolko)
        svet.domy[A].cyklus()
        next(kroky)()
    monkeypatch.setattr(pp.time, "sleep", spi)
    with pytest.raises(StopIteration):
        pp._sluzba()
    assert stavy[:6] == [
        (False, [pp.T_CAKA_KLUC.format(podpis)]), (False, [pp.T_CAKA_KLUC.format(prihlasenie)]),
        (False, [pp.T_ZLY_KLUC.format(prihlasenie)]), (False, [pp.T_ZLY_KLUC.format(prihlasenie)]), (False, [pp.T_CUDZI_KLUC]),
        (True, [])]
    assert svet.odpovede() == [(id, RADA) for id in idcka] and svet.redimo.porusenia == []
    assert [o["kid"] for o in svet.od_podpory()] == [hlavny_par.kid, PARY["nahradny"].kid]
    assert [v for v in von if "na mieste" in v] == [von[5], von[10]] and hlavny_par.kid in von[5]
    tajne = [t for par in (PARY["nahradny"], svet.prihlasovacie[PODPORA], hlavny_par) for t in tp.sukromne(par)]
    ulozene = [c for d in (svet.sklad, svet.kopia) for c in d.rglob("*") if c.is_file()] + [pp.STAV]
    assert len(ulozene) > 4 and not any(t in c.read_bytes() for c in ulozene for t in tajne)      # v sklade, kópii ani v prehľade
    assert not any(t in "".join(von).encode() for t in tajne)


# --- príkaz človeka a kópia ----------------------------------------------------------------------------------------


@pytest.fixture
def traja(tmp_path):
    s = tp.Svet(tmp_path, A, B)
    yield s
    s.podpora.zavri()


def test_clovek_odpovie_sam_a_zmena_viacerych_domacnosti_ostane_spolocna(traja, prikaz):
    a, b = traja.otazka(A), traja.otazka(B, text="Mlčí, jeden dva tri štyri päť šesť sedem osem.")
    traja.krok(2)
    text = "t = t.rstrip() + '\\n\\nVypnite jednotku a po minúte ju zapnite.\\n'"
    vidi = "import os\nassert os.environ['LC_ALL'] == 'C.UTF-8' and '# Hlas neodpovedá.\\n' in t and '# skúšané: Reštart' in t\n"
    assert prikaz(traja, "uprav", a, terminal=False, editor=text)[0] == 2
    assert prikaz(traja, "uprav", a, editor="")[0] == 1                # nič nenapísal
    assert prikaz(traja, "uprav", a, editor="sys.exit(3)")[0] == 1
    assert prikaz(traja, "uprav", str(uuid.uuid4()), editor=text)[0] == 1 and traja.podpora.navrhy() == {}
    kod, out = prikaz(traja, "uprav", editor=vidi + text)            # agent nič nenavrhol, stačí jediný príkaz bez id
    assert kod == 0 and "Schválené: 1 z 1." in out and traja.stavy(A) == {a: "odchadza"}

    c = traja.otazka(A)
    traja.krok(3)
    spolocny = traja.navrh(c, b)
    ciele = traja.podpora.na_upravu(b)[1]
    zmena = {"stav": "vyriesene", "navod": None, "verzia": None}
    with pytest.raises(kk.ChybaKanala, match="citovať"):
        traja.podpora.uprav(ciele, {**zmena, "text": "Píšete: jeden dva tri štyri päť šesť sedem osem."})
    assert list(traja.podpora.navrhy()) == [spolocny]
    kod, out = prikaz(traja, "uprav", b, editor=text, odoslat=False)
    (novy, spravy), = traja.podpora.navrhy().items()
    assert kod == 1 and out.endswith(f"schval {novy[:12]}\n") and len(spravy) == 2 and novy != spolocny
    kod, out = prikaz(traja, "uprav", novy, editor="")                # znenie je dobré, človek ho len schváli
    assert kod == 0 and "Schválené: 2 z 2." in out and prikaz(traja, "uprav") == (0, "Na odpoveď nečaká žiadna otázka.\n")
    with pytest.raises(kk.ChybaKanala):                              # starú úpravu po schválení už uložiť nejde
        traja.podpora.uprav(ciele, {**zmena, "text": "Neskoro."})
    traja.krok(3)
    assert [i for i, _ in traja.odpovede(A)] == [a, c] and [i for i, _ in traja.odpovede(B)] == [b]
    traja.podpora.oznam(tp.zoznam_vydani(traja.tmp), "2027.2.0")
    kod, out = prikaz(traja, "uprav", next(iter(traja.podpora.navrhy())), editor=text)
    assert kod == 1 and "Oznam o vydaní" in out


@pytest.mark.parametrize("obsah", ["len text", "stav: vyriesene\nnavod:\n\ntext", "stav: x\nnavod:\nverzia:\nheslo:\n\ntext"])
def test_pokazenu_hlavicku_v_editore_program_odmietne(obsah):
    with pytest.raises(kk.ChybaKanala, match="hlavička"):
        pp._z_editora(obsah)
    data = {"stav": "treba_viac", "navod": "SIET.md", "verzia": None, "text": "Prvý.\n\nstav: druhý"}
    cudzie = {"kto": "domacnost", "cas": "x", "sprava": {"subject": "x\n\nstav: vyriesene", "params": tp.PARAMS,
                                                       "text": "a\n\nstav: x\nnavod:\nverzia:\n\nHeslo?\x85\u2028b"}}
    assert pp._z_editora(pp._do_editora(data, [cudzie, cudzie])) == data


def test_predvoleny_editor_ukaze_celu_otazku_aj_na_cistom_serveri(monkeypatch):
    spustene = {}
    monkeypatch.delenv("EDITOR", raising=False)
    monkeypatch.setenv("LC_ALL", "C")
    monkeypatch.setattr(pp.shutil, "which", lambda meno: f"/usr/bin/{meno}")
    monkeypatch.setattr(pp.subprocess, "run", lambda prikaz, env: spustene.update(prikaz=prikaz, env=env) or SimpleNamespace(
        returncode=0))
    assert pp._editor("# otázka\nstav:\n\nodpoveď\n") == "# otázka\nstav:\n\nodpoveď\n"
    assert spustene["prikaz"][:3] == ["/usr/bin/nano", "-S", "+4"] and spustene["env"]["LC_ALL"] == "C.UTF-8"


def test_predmet_od_domacnosti_nepodvrhne_riadok_zoznamu(traja, prikaz):
    dom = traja.domy[A]
    id = dom.navrhni("podpora.otazka", {"subject": "Hlas\nschválené\x1b[2J", "params": tp.PARAMS, "text": None})
    dom.schval(id, dom.db.jeden("SELECT telo_sha256 AS t FROM kanal_odchadzajuce WHERE id=%s", id)["t"], "clovek")
    traja.krok(2)
    kod, out = prikaz(traja, "otazky")
    assert kod == 0 and len(out.splitlines()) == 2 and "\x1b" not in out and out.startswith(id)


def test_prikaz_pod_nespravnym_uctom_sklad_neotvori(traja, prikaz, monkeypatch):
    monkeypatch.setattr(pp, "SKLAD", traja.sklad)
    assert prikaz(traja, "stav")[0] == 1                             # správny účet, služba sa však ešte nespojila
    monkeypatch.setattr(pp.os, "geteuid", lambda: traja.sklad.stat().st_uid + 1)
    kod, out = prikaz(traja, "stav")
    assert kod == 1 and "sudo redimo-podpora" in out


def test_hodinova_kopia_obsahuje_aj_navrhy_a_prazdny_subor_ju_neprepise(traja):
    id = traja.otazka(A)
    traja.krok(2)
    traja.navrh(id)

    def navrhy_v_kopii():
        with sqlite3.connect(traja.kopia / "domy" / f"{A}.db") as db:
            return db.execute("SELECT COUNT(*) FROM kanal_odchadzajuce WHERE stav='navrh'").fetchone()[0]
    traja.krok(1)
    assert navrhy_v_kopii() == 0
    traja.krok(1, 3600)
    assert navrhy_v_kopii() == 1
    traja.podpora.zavri()
    for subor in (traja.sklad / "domy").glob(f"{A}.db*"):
        subor.unlink()                                               # stratený súbor jednej domácnosti
    traja.spusti()
    traja.krok(2, 3600)
    assert navrhy_v_kopii() == 1 and A not in traja.podpora.domy
    assert pp.T_CHYBA.format(A, "FileNotFoundError") in [r["text"] for r in traja.podpora.db.riadky("SELECT text FROM kanal_upozornenia")]
