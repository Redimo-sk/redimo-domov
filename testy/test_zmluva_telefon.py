"""Zmluva medzi obalom pre Android a serverom domu: čo telefón na pozadí posiela a čo z odpovede číta.

Cesty, metódy, mená polí a hlavičiek, hodnoty udalostí aj to, ako obal číta prúd, skúška vyčíta zo zdrojov obalu
(jadro/android/src) a z obrazovky behnapozadi.js. Nič z toho neopisuje ručne a pošle to skutočnému serveru zo skúšky servera
aplikácie (testy/test_app.py). Keď sa zmení jedna strana bez druhej, skúška padne.

Rozšírenie o ďalšiu žiadosť obalu: pridajte ju do ZIADOSTI (súbor, metóda, pomocné metódy s poliami) a hodnoty jej nových polí
a hlavičiek do hodnoty(). Pole alebo hlavička, pre ktorú hodnota chýba, skúšku zastaví. Poloha z Meranie.java skladá telo
inak, jej polia a tvar bodu číta poloha_obalu().

Obrazovka kdesme.js sa nespúšťa. Skúška z nej vyčíta polia, ktoré číta a posiela, a porovná ich so skutočnými odpoveďami servera.

Kód na prípravu tabletu skúška porovná s tým, čo čítajú AndroidManifest.xml, Spravca.prevezmi a Priprava. Zobudenie tabletu pohybom
s tým, čo posielajú a čítajú panely.js, zariadenie.js a app.js, a s mostom Obal v Obrazovka.java.
"""
import io
import re
import socket
import threading
from datetime import datetime
from types import MappingProxyType, SimpleNamespace
from urllib.parse import urlencode, urlsplit
from zoneinfo import ZoneInfo

import pytest

from testy.test_app import RA, app, citaj_udalosti, dalsie, svet, teraz, zdroj  # noqa: F401 - svet je pre všetky skúšky
from testy.test_app import DOMA, ZMLUVA, Telefon, hlasenie_tabletu, vydaj, vyber_pripravu, zobud
import kardea_app_pozadie as pozadie  # noqa: E402 - cestu k programom pridá test_app

ZDROJE = RA / "jadro" / "android" / "src" / "sk" / "redimo" / "domov"
# meno → (súbor, metóda, ktorá žiadosť posiela, metódy, z ktorých pridáva nepovinné polia)
ZIADOSTI = {"stav": ("Sluzba.java", "posli", ("bateria",)), "prud": ("Spravy.java", "spoj", ()),
            "poloha": ("Meranie.java", "posli", ())}
SUHLASY = {"pritomnost_aplikacia": True, "pozadie_spravy": True}
NOVSIE_POLIA = {"id": None, "cislo": "99", "android": "15", "poloha": ",".join("0" * 2)}   # id doplní skúška: číslo iného telefónu


def java(subor):
    return (ZDROJE / subor).read_text(encoding="utf-8")


def telo(text, metoda):
    """Telo metódy zo zdroja v Jave, od jej hlavičky po zodpovedajúcu zátvorku. Volanie metódy sa za hlavičku nepovažuje."""
    m = re.search(rf"\b{metoda}\([^)]*\)[^;{{]*\{{", text)
    assert m, f"V obale chýba metóda {metoda}."
    hlbka, i = 1, m.end()
    while hlbka:
        hlbka += {"{": 1, "}": -1}.get(text[i], 0)
        i += 1
    return text[m.end():i - 1]


def ziadost(meno):
    """(HTTP metóda, cesta, povinné polia, nepovinné polia, hlavičky) žiadosti tak, ako ju zloží obal. Hodnota hlavičky je text
    z obalu, None, keď ju obal počíta za behu."""
    subor, metoda, pomocne = ZIADOSTI[meno]
    text = java(subor)
    t = telo(text, metoda)
    cesta = re.search(r'spojenie\([^;]*"(/[^"]+)"\)', t)[1]
    polia = re.findall(r'"&?([a-z]+)="', t)
    nepovinne = [p for pomocna in pomocne for p in re.findall(r'"&?([a-z]+)="', telo(text, pomocna))]
    hlavicky = {k: v[1:-1] if re.fullmatch(r'"[^"]*"', v) else None
                for k, v in re.findall(r'setRequestProperty\("([\w-]+)",\s*([^;]*)\);', t)}
    return ("POST" if "setDoOutput(true)" in t else "GET"), cesta, polia, nepovinne, hlavicky


def kody(meno):
    """Stavy odpovede, na ktoré obal v tej žiadosti reaguje. Ostatné berie ako neúspech a skúsi to neskôr."""
    subor, metoda, _ = ZIADOSTI[meno]
    return {int(k) for k in re.findall(r"kod == (\d+)", telo(java(subor), metoda))}


def hodnoty(kluc):
    """Čo obal do polí a hlavičiek dosadí za behu."""
    return {"kluc": kluc, "co": "wifi", "pred": "5", "percent": "80", "nabija": "1",
            "X-Pozadie": kluc, "Origin": "https://domov.local", "Last-Event-ID": "0", "X-Vypnute": "0", "X-Nezobrazene": "0"}


def posli(t, meno, kluc, bez=(), navyse=None, cesta=None):
    """Žiadosť presne podľa obalu, bez sušienky. `bez` vynechá polia alebo hlavičky, `navyse` pridá, čo pošle novšie vydanie."""
    metoda, predpis, polia, nepovinne, hlavicky = ziadost(meno)
    h, navyse = hodnoty(kluc), dict(navyse or {})
    telo_ = {p: h[p] for p in [*polia, *nepovinne] if p not in bez}
    hlavy = {k: h[k] if v is None else v for k, v in hlavicky.items() if k not in bez}
    if metoda == "POST":
        telo_.update(navyse)
    else:
        hlavy.update(navyse)
    susienka, t.susienka = t.susienka, ""
    try:
        return t.volaj(metoda, cesta or predpis, telo_ if metoda == "POST" else None, **hlavy)
    finally:
        t.susienka = susienka


@pytest.fixture
def dom(svet, monkeypatch):
    svet.jadro.pritomnost = app.Pritomnost(svet.priecinok / "stav")
    monkeypatch.setattr(svet.jadro, "v_domacej_sieti", lambda adresa: True)
    monkeypatch.setattr(app, "PRUD_POZADIA", 1)
    svet.profil(suhlasy=MappingProxyType(SUHLASY))
    return svet


def zapni(t):
    """Obrazovka behnapozadi.js zapne beh na pozadí a správy presne s poliami, ktoré posiela, a kľúč odovzdá obalu."""
    js = zdroj("behnapozadi.js")
    volania = [set(re.findall(r"(\w+):", polia)) for polia in re.findall(r'vybav\("/app/pozadie", \{([^}]*)\}\)', js)]
    assert {"akcia", "id"} in volania and {"akcia", "hodnota", "id"} in volania
    cita = set(re.findall(r"\bo\.(\w+)", js))
    o = t.post("/app/pozadie", akcia="zapni", id=t.id)
    assert o.kod == 200 and {"ok", "kluc", "spravy"} <= cita & set(o.json) and type(o.json["spravy"]) is bool
    kluc = o.json["kluc"]
    assert re.fullmatch(re.search(r'KLUC = Pattern\.compile\("([^"]+)"\)', java("Obrazovka.java"))[1], kluc)   # Obal.pozadie ho prijme
    s = t.post("/app/pozadie", akcia="spravy", hodnota="1", id=t.id)
    assert s.kod == 200 and s.json["spravy"] is True and {"ok", "spravy"} <= cita & set(s.json)
    return kluc


def test_hlasenie_na_pozadi_ma_tvar_zo_sluzba_posli(dom):
    metoda, cesta, polia, nepovinne, hlavicky = ziadost("stav")
    assert (metoda, cesta, hlavicky["Content-Type"]) == ("POST", "/app/pozadie/stav", "application/x-www-form-urlencoded")
    udalosti = re.findall(r'"([a-z]+)"', telo(java("Pritomnost.java"), "naRade"))
    assert set(udalosti) == set(app.UDALOSTI)                                       # wifi, bezwifi, tep
    t = dom.telefon("Jana")
    kluc = zapni(t)
    assert kody("stav") == {200, 401}
    assert posli(t, "stav", kluc).kod == 200
    z = dom.jadro.pritomnost.jeho(dom.osoba("jana"))
    assert z["ozvalo"] and z["stav"] == app.DOMA
    # povinné je, čo obal posiela vždy; batériu len keď ju Android povie
    for pole in polia:
        assert posli(t, "stav", kluc, bez=(pole,)).kod != 200, pole
    for pole in nepovinne:
        assert posli(t, "stav", kluc, bez=(pole,)).kod == 200, pole
    for co in udalosti:
        susienka, t.susienka = t.susienka, ""
        try:
            assert t.volaj("POST", cesta, {**hodnoty(kluc), "co": co}).kod == 200, co
        finally:
            t.susienka = susienka
    assert posli(t, "stav", kluc[:-1] + ("A" if kluc[-1] != "A" else "B")).kod == 401   # telefón kľúč zahodí


def test_prud_sprav_ma_tvar_zo_spravy_spoj_a_cita_ho_udalosti_java(dom):
    metoda, cesta, polia, _, hlavicky = ziadost("prud")
    assert (metoda, cesta, polia) == ("GET", "/app/pozadie/prud", [])
    assert {"X-Pozadie", "Last-Event-ID", "X-Vypnute", "X-Nezobrazene"} <= set(hlavicky) and hlavicky["Accept"] == "text/event-stream"
    u = java("Udalosti.java")
    assert set(re.findall(r'"(\w+)"\.equals\(pole\)', u)) == {"event", "data", "id"}                      # ako citaj_udalosti
    assert re.search(r'CISLO = Pattern\.compile\("([^"]+)"\)', u)[1] == "[0-9]{1,15}"
    ticho = 1
    for cinitel in re.search(r"TICHO_MS = ([0-9_ *]+);", u)[1].split("*"):
        ticho *= int(cinitel.replace("_", ""))
    assert max(app.OZVENA_POZADIA, app.OZVENA_VONKU) * 1000 < ticho                  # ozvena príde skôr, než telefón spojenie zavrie
    s = java("Spravy.java")
    druhy = set(re.findall(r'"(\w+)"\.equals\(x\.druh\)', s))
    povinne = set(re.findall(r'm\.getString\("(\w+)"\)', telo(s, "ukaz")))
    nepovinne = set(re.findall(r'm\.opt\w+\("(\w+)"', telo(s, "ukaz") + telo(s, "spracuj")))
    assert kody("prud") == {200, 401, 403}
    t = dom.telefon("Jana")
    assert posli(t, "prud", "").kod == 401
    kluc = zapni(t)
    j, o = dom.jadro, dom.osoba("jana")
    assert j._napis({o}, "Prvá.") and j._napis({o}, "Druhá.")
    r = posli(t, "prud", kluc)
    assert r.kod == 200 and r.hlavicky.get_content_type() == "text/event-stream"
    udalosti, _ = citaj_udalosti(io.BytesIO(r.telo))
    assert [u[0] for u in udalosti] == ["sprava", "sprava"] and {u[0] for u in udalosti} <= druhy
    for _, data, _ in udalosti:
        assert povinne <= set(data) <= povinne | nepovinne, data
    assert [c for *_, c in udalosti] == [0, 2]                                      # číslo má až posledná, potvrdí celú dávku
    r = posli(t, "prud", kluc, navyse={"Last-Event-ID": "2"})
    assert r.kod == 200 and citaj_udalosti(io.BytesIO(r.telo))[0] == []
    assert not dom.mozog.db.riadky("SELECT * FROM aplikacia_spravy")
    assert t.post("/app/pozadie", akcia="spravy", hodnota="0", id=t.id).json["spravy"] is False
    assert posli(t, "prud", kluc).kod == 403                                        # správy vypnuté, kľúč si telefón nechá


def test_novsie_vydanie_obalu_server_neodmietne_a_nezmiatne(dom, monkeypatch):
    """Novšie vydanie pridá do hlásenia polia id, cislo, android a poloha, do prúdu hlavičku X-Hovory a novú žiadosť
    /app/pozadie/hovor. Server ich ticho preskočí, nič z nich neverí a novú cestu odmietne obyčajným 404."""
    jana, peter = dom.telefon("Jana"), dom.telefon("Peter")
    kluc = zapni(jana)
    navyse = {**NOVSIE_POLIA, "id": peter.id}
    assert posli(jana, "stav", kluc, navyse=navyse).kod == 200                      # za Janu, aj keď id patrí Petrovi
    assert dom.jadro.pritomnost.jeho(dom.osoba("jana"))["ozvalo"] and dom.jadro.pritomnost.jeho(dom.osoba("peter")) is None
    assert posli(jana, "stav", "", navyse=navyse).kod == 401                        # bez kľúča nepomôže ani id
    assert dom.jadro._napis({dom.osoba("jana")}, "Prvá.")
    r = posli(jana, "prud", kluc, navyse={"X-Hovory": "1"})
    assert r.kod == 200 and [d["text"] for _, d, _ in citaj_udalosti(io.BytesIO(r.telo))[0]] == ["Prvá."]
    for metoda in ("GET", "POST"):
        o = posli(jana, "prud" if metoda == "GET" else "stav", kluc, cesta="/app/pozadie/hovor")
        assert (o.kod, o.json["ok"]) == (404, False)
    assert posli(jana, "stav", kluc).kod == 200                                     # kľúč po novej ceste stále platí
    # druhý vstup, len pre pozadie: hlásenie, prúd a poloha, nič iné ani nová cesta
    s = socket.create_server(("127.0.0.1", 0))
    with app.Server(s.getsockname(), dom.jadro, dom.server.tls, dom.server.autorita, s) as server:
        monkeypatch.setattr(dom, "port", s.getsockname()[1])
        threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
        try:
            assert posli(jana, "stav", kluc, navyse=navyse).kod == 200
            assert posli(jana, "prud", kluc, navyse={"X-Hovory": "1"}).kod == 200
            assert posli(jana, "prud", kluc, cesta="/app/pozadie/hovor").kod == 404
            ine = {(m, c.replace("{id}", "x")) for m, c in app.TRASY} - app.VZDIALENE
            for metoda, cesta in sorted(ine):
                assert jana.volaj(metoda, cesta, {} if metoda == "POST" else None).kod == 404, (metoda, cesta)
            assert app.VZDIALENE == {("POST", ziadost("stav")[1]), ("GET", ziadost("prud")[1]), ("POST", ziadost("poloha")[1])}
            assert posli(jana, "stav", kluc).kod == 200
        finally:
            server.shutdown()


# --- poloha z Meranie.posli a obrazovka kdesme.js ------------------------------------------------------------------------


def poloha_obalu():
    """Čo obal pri polohe posiela a ako číta odpoveď, vyčítané zo zdrojov Meranie.java a Poloha.java."""
    m, p = java("Meranie.java"), java("Poloha.java")
    t = telo(m, "posli")
    skladanie = re.search(r"byte\[\] telo = \((.*?)\)\.getBytes", t)[1]
    nove = int(re.search(r"NOVE_OBDOBIE = (\d+);", p)[1])
    return SimpleNamespace(
        polia=list(dict.fromkeys(re.findall(r'[&"](\w+)=', skladanie))), co=re.findall(r'"&co=(\w+)', skladanie),
        bod=re.search(r'format\(Locale\.ROOT, "(\[[^"]+\])"', telo(p, "telo"))[1],
        hlavicka=re.search(r'getHeaderField\("([\w-]+)"\)', t)[1],
        vypnuta=re.search(r'"([\w-]+)"\.equals\(chyba\)', telo(p, "odpoved"))[1],
        obdobie=re.compile(re.search(r'OBDOBIE = Pattern\.compile\("((?:[^"\\]|\\.)*)"\)', m)[1].replace('\\"', '"')),
        precita=int(re.search(r"new byte\[(\d+)\]", t)[1]), nove=nove,
        kody={int(k) for k in re.findall(r"kod == (\d+)", telo(m, "krok") + telo(p, "vybavene"))} | {nove},
        davka=int(re.search(r"DAVKA = (\d+)", p)[1]), rozostup=int(re.search(r"ROZOSTUP_MS = ([0-9_]+);", p)[1].replace("_", "")))


def posli_polohu(t, o, kluc, obdobie, body=None):
    """Žiadosť presne ako Meranie.posli, bez sušienky, body [(pred sekundami, šírka, dĺžka, presnosť)] vo formáte Poloha.telo.
    Vráti (kód, nové obdobie) tak, ako ich spracujú Poloha.odpoved a Meranie.posli: neoznačená 403 je 0."""
    metoda, cesta, _, _, hlavicky = ziadost("poloha")
    polia = dict(zip(o.polia, (kluc, obdobie, o.co[0] if body is None else o.co[1])))
    if body is not None:
        polia[o.polia[3]] = "[" + ",".join(o.bod % b for b in body) + "]"
    h = hodnoty(kluc)
    susienka, t.susienka = t.susienka, ""
    try:
        r = t.volaj(metoda, cesta, polia, **{k: h[k] if v is None else v for k, v in hlavicky.items()})
    finally:
        t.susienka = susienka
    kod = 0 if r.kod == 403 and r.hlavicky.get(o.hlavicka) != o.vypnuta else r.kod
    znacka = o.obdobie.search(r.telo[:o.precita].decode("ascii", "replace")) if kod == o.nove else None
    return kod, znacka and znacka[1]


def test_poloha_z_merania_a_odpovede_ktore_cita_kdesme_js(dom, monkeypatch):
    o = poloha_obalu()
    metoda, cesta, _, _, hlavicky = ziadost("poloha")
    assert (metoda, cesta, hlavicky["Content-Type"]) == ("POST", "/app/pozadie/poloha", "application/x-www-form-urlencoded")
    assert o.polia == ["kluc", "obdobie", "co", "body"] and o.co == ["rovnaka", "body"] and o.kody == {200, 400, 401, 403, 409, 429}
    assert (o.hlavicka, o.vypnuta) == ("X-Portal-Chyba", pozadie.VYPNUTA) and o.davka == pozadie.NAJVIAC_BODOV
    assert o.rozostup >= pozadie.ROZOSTUP_MS                                        # telefón čaká dlhšie, než dom vyžaduje
    js, mapa = zdroj("kdesme.js"), zdroj("mapa.js")
    cita = set(re.findall(r"\.(\w+)", js))
    dom.profil(suhlasy=MappingProxyType({**SUHLASY, "poloha": True}))
    peter, jana = dom.telefon("Peter"), dom.telefon("Jana")
    p, j = dom.osoba("peter"), dom.osoba("jana")
    kluc = zapni(peter)                                                             # behnapozadi.js, kľúč dostane Obal.pozadie
    assert posli_polohu(peter, o, kluc, "") == (403, None)                          # kým to človek nepotvrdí, telefón nemeria
    # obrazovka pred súhlasom: čo číta, to dom posiela, stálych príjemcov ani čitateľov niet
    stav = peter.get("/app/poloha").json
    ja, volby = stav["ja"], {"osoba", "meno", "zapnute", "uchovat", "divaci", "stali", "citaju", "mozni", "historia", "smie", "koniec"}
    assert {"ja", "ludia", "deti", "suhlas"} <= set(stav) & cita and stav["ludia"] == stav["deti"] == []
    assert set(ja) == volby and volby <= cita and ja["stali"] == ja["citaju"] == []
    assert ja["mozni"] == [{"osoba": j, "meno": dom.jadro.kto(j).meno}] and ja["divaci"] == []
    assert "mapa" not in stav and not re.search(r"https?://", js + mapa)            # mapový podklad z cudzej služby nie je
    # potvrdenie s poľami, ktoré posiela obrazovka súhlasu, a len s dĺžkami, ktoré ponúka
    volania = [set(re.findall(r"(\w+):", x)) for x in re.findall(r"uloz\(\{([^}]*)\}\)", js)]
    assert {"akcia", "osoba", "divaci", "uchovat", "suhlas"} in volania and {"akcia"} in volania and {"akcia", "osoba"} in volania
    doby = re.findall(r'\["(\w+)", "[^"]+"\]', re.search(r"const DOBY = \[(.*?)\];", js)[1])
    assert doby == ["0", str(pozadie.NAJVIAC_DNI)]                                  # len posledná poloha a 30 dní
    ciarka = re.search(r'vybrani\.join\("(.)"\)', js)[1]
    for doba in doby:
        v = peter.post("/app/poloha", akcia="potvrd", osoba=p, divaci=ciarka.join(m["osoba"] for m in ja["mozni"]), uchovat=doba,
                       suhlas=stav["suhlas"])
        assert v.kod == 200 and v.json["ja"]["zapnute"] and v.json["ja"]["uchovat"] == int(doba), v.telo
    # telefón: prvá správa obdobie nepozná, bod spred súhlasu dom neuloží
    dalsie(monkeypatch)
    s, d = 30 + 1 / 7, 10 - 1 / 3
    kod, znacka = posli_polohu(peter, o, kluc, "", [(5, s, d, 12)])
    assert kod == o.nove and znacka
    dalsie(monkeypatch)
    assert posli_polohu(peter, o, kluc, znacka, [(pozadie.ROZOSTUP_MS // 500 + 20, s, d, 40), (5, s, d, 12)]) == (200, None)
    riadok, = jana.get("/app/poloha").json["ludia"]
    miesto = {"osoba", "meno", "trasa", "stav", "od", "naposledy", "presnost", "sirka", "dlzka"}
    assert set(riadok) == miesto and miesto - {"sirka", "dlzka"} <= cita and {"sirka", "dlzka"} <= set(re.findall(r"\.(\w+)", mapa))
    stavy = set(re.findall(r'\.stav [!=]== "(\w+)"', js))
    assert {"caka", "zive", "mlci", "vypnute"} == stavy and riadok["stav"] == "zive"
    assert (riadok["osoba"], riadok["trasa"], riadok["presnost"]) == (p, True, 12)
    assert all(datetime.fromisoformat(riadok[k]).tzinfo for k in ("od", "naposledy"))   # new Date() v obrazovke ho prečíta s posunom
    assert peter.get("/app/poloha").json["ja"]["stav"] == "zive"
    # trasa s parametrami obrazovky: kdesme.js číta čas b[0], mapa b[1] a b[2]
    parametre = re.findall(r"[?&](\w+)=", re.search(r'"/app/poloha/trasa\?[^;]*', js)[0])
    assert parametre == ["osoba", "den"]
    den = teraz().astimezone(ZoneInfo(dom.jadro.dom.profil.casove_pasmo)).date()
    body = jana.get("/app/poloha/trasa?" + urlencode(dict(zip(parametre, (p, den))))).json["body"]
    poslane = [float(x) for x in (o.bod % (5, s, d, 12)).strip("[]").split(",")[1:3]]   # presne tak, ako ich zapísal telefón
    assert [[type(b[0]), b[1], b[2]] for b in body] == [[int, *poslane]]
    dalsie(monkeypatch)
    assert posli_polohu(peter, o, kluc, znacka) == (200, None)                      # v pokoji len „nič sa nezmenilo“
    # vymazanie: otázka pre človeka, potom nové obdobie
    otazka = peter.post("/app/poloha", akcia="vymaz")
    assert otazka.kod == 409 and otazka.json["otazka"] and "otazka" in cita
    potvrdene = re.search(r'\{\.\.\.polia, potvrdene: "(\w+)"\}', js)[1]
    hotovo = peter.post("/app/poloha", akcia="vymaz", potvrdene=potvrdene).json
    assert hotovo["ok"] and hotovo["sprava"] and not hotovo["ja"]["historia"]
    dalsie(monkeypatch)
    kod, nova = posli_polohu(peter, o, kluc, znacka, [(1, s, d, 12)])
    assert kod == o.nove and nova != znacka
    # vypnutie vymaže všetko, telefón prestane merať a divák nevidí nič
    vypnute = peter.post("/app/poloha", akcia="vypni").json
    assert vypnute["ok"] and vypnute["sprava"] and jana.get("/app/poloha").json["ludia"] == []
    dalsie(monkeypatch)
    assert posli_polohu(peter, o, kluc, nova) == (403, None)
    dom.profil(suhlasy=MappingProxyType(SUHLASY))
    assert peter.get("/app/poloha").kod == 403 and "[401, 403, 404].includes(odpoved.status)" in zdroj("spojenie.js")
    # most Obal: mená príjemcov do Obal.poloha a stav merania z Obal.stav
    obrazovka = java("Obrazovka.java")
    assert re.search(r"@JavascriptInterface public void poloha\(String \w+\)", obrazovka) and "OBAL.poloha(komu(" in js
    assert '.put("poloha", Meranie.stav(' in obrazovka
    assert set(re.findall(r'\.poloha [!=]== "(\w+)"', js)) <= set(re.findall(r'"(\w+)"', telo(java("Meranie.java"), "stav")))
    assert "import {zapni as zapniPozadie}" in js and "export const zapni = " in zdroj("behnapozadi.js")


# --- príprava tabletu a zobudenie pohybom ----------------------------------------------------------------------------------


def test_kod_na_pripravu_tabletu_ma_tvar_pre_sprievodcu_androidu_a_spravca_prevezmi(svet, monkeypatch):
    """Kľúče QR sú konštanty DevicePolicyManager: hodnota je android.app.extra. a meno konštanty bez EXTRA_."""
    manifest = (RA / "jadro" / "android" / "AndroidManifest.xml").read_text(encoding="utf-8")
    balik = re.search(r'<manifest [^>]*package="([\w.]+)"', manifest)[1]
    spravca = re.search(r'<receiver android:name="(\.Spravca)"[^>]*android:permission="android\.permission\.BIND_DEVICE_ADMIN"',
                        manifest)
    assert spravca and app.SPRAVCA_TABLETU == f"{balik}/{spravca[1]}"
    assert re.search(r'<activity android:name="\.Priprava"[^>]*BIND_DEVICE_ADMIN.*?GET_PROVISIONING_MODE', manifest, re.S)
    prevezmi = telo(java("Spravca.java"), "prevezmi")
    bundle = re.search(r"getParcelableExtra\(DevicePolicyManager\.(EXTRA_\w+)\)", prevezmi)[1]
    assert "getString(Obrazovka.ADRESA)" in prevezmi and "matches(Kod.ADRESA)" in prevezmi
    assert f"DevicePolicyManager.{bundle}, dom" in java("Priprava.java")          # sprievodca ho vráti aj v druhej otázke
    kluc = re.search(r'\bADRESA = "(\w+)"', java("Obrazovka.java"))[1]
    vzor = re.search(r'static final String ADRESA = "((?:[^"\\]|\\.)*)";', java("Kod.java"))[1].replace("\\\\", "\\")
    videl = []
    vydaj(svet, 4)
    monkeypatch.setattr(app, "_qr", lambda text: f"QR {text} ")
    assert app.priprav_tablet(svet.jadro, DOMA, videl.append) == 0
    qr, _ = vyber_pripravu(videl)
    extra, admin = "android.app.extra." + bundle.removeprefix("EXTRA_"), "android.app.extra.PROVISIONING_DEVICE_ADMIN_"
    assert set(qr) == {extra, *(admin + k for k in ("COMPONENT_NAME", "PACKAGE_DOWNLOAD_LOCATION", "SIGNATURE_CHECKSUM"))}
    assert qr[extra] == {kluc: svet.jadro.meno} and re.fullmatch(vzor, qr[extra][kluc])                 # Spravca ju prijme
    assert qr[admin + "COMPONENT_NAME"] == app.SPRAVCA_TABLETU
    # odtlačok podpisu v tom istom tvare, aký zapisuje zostav.sh do popisu vydania
    podpis = (RA / "jadro" / "android" / "podpis.sha256").read_text(encoding="ascii").strip()
    assert qr[admin + "SIGNATURE_CHECKSUM"] == app.b64url(bytes.fromhex(podpis))
    assert "xxd -r -p | base64 -w0 | tr '+/' '-_' | tr -d '='" in (RA / "jadro" / "android" / "zostav.sh").read_text(encoding="utf-8")
    # balík si sprievodca vezme bez prihlásenia z trasy, ktorú server má
    adresa = urlsplit(qr[admin + "PACKAGE_DOWNLOAD_LOCATION"])
    assert app.TRASY[("GET", adresa.path)] == ("balik", True) and "priprava" in ZMLUVA["paths"][adresa.path]["get"]["description"]
    assert Telefon(svet).get(f"{adresa.path}?{adresa.query}").kod == 200


def test_zobudenie_tabletu_ma_tvar_ktory_citaju_obrazovky_a_most_obal(svet):
    panely, zariadenie_js, app_js, obrazovka = zdroj("panely.js"), zdroj("zariadenie.js"), zdroj("app.js"), java("Obrazovka.java")
    # telefón správcu: čo posiela a čo z odpovede číta
    volanie = re.search(r'vybav\("(/app/tablet/zobudenie)", \{([^}]*)\}\)', panely)
    assert volanie and set(re.findall(r"(\w+):", volanie[2])) == {"id", "zobudenie"} and 'chce ? "1" : "0"' in volanie[2]
    assert "o.ok && o.id === t.id && o.zobudenie === chce" in panely and 'typeof t.zobudenie === "boolean"' in panely
    # tablet: voľbu berie len s spolocny.zobudenie a kameru zapína mostom Obal
    assert "p.spolocny.zobudenie === true" in zariadenie_js and 'typeof o.zobudenie === "boolean"' in zariadenie_js
    assert "Number.isSafeInteger(o.zmena)" in zariadenie_js and "Obal.pohyb(chce)" in app_js
    assert 'addJavascriptInterface(new Most(), "Obal")' in obrazovka
    assert re.search(r"@JavascriptInterface public void pohyb\(boolean \w+\)", obrazovka)
    assert '.put("pohyb", ' in obrazovka and '.put("kamera", ' in obrazovka and '.put("telefon", ' in obrazovka
    # obraz ani zvuk z tabletu nikam nejde: pohyb je len udalosť v stránke, ktorá rozsvieti obrazovku
    udalost = re.search(r'addEventListener\("app-pohyb", \(\) => \{(.*?)\n\}\);', app_js, re.S)[1]
    assert not re.search(r"vybav|fetch|Obal\.", udalost)
    for subor in ("Pohyb.java", "Rozdiel.java", "Kamera.java"):
        assert not re.search(r"URL|Socket|spojenie|Http", java(subor)), subor
    # skutočné odpovede servera podľa zmluvy
    svet.profil(suhlasy=MappingProxyType({"tablet_zobudenie": True}))
    jana, tablet = svet.telefon("Jana"), svet.telefon(None)
    hlasenie_tabletu(tablet)
    assert type(jana.dom()["tablety"][0]["zobudenie"]) is bool and tablet.dom()["spolocny"]["zobudenie"] is True
    o = zobud(jana, tablet, True).json
    opis_trasy = ZMLUVA["x-volitelne-trasy"]["/app/tablet/zobudenie"]
    assert set(o) == {"ok", "id", "zobudenie"} and all(k in opis_trasy.partition("Odpoveď")[2] for k in o)
    h = hlasenie_tabletu(tablet)
    opis_hlasenia = ZMLUVA["paths"]["/app/zariadenie"]["post"]["responses"]["200"]["description"]
    assert set(h) == {"ok", "obal", "zobudenie", "zmena"} and all(k in opis_hlasenia for k in ("zobudenie", "zmena"))
    assert h["zobudenie"] is True and type(h["zmena"]) is int and h["zmena"] >= 0
