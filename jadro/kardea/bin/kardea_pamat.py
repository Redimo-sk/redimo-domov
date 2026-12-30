#!/usr/bin/env python3
"""Pamäť domácnosti: čo si má asistentka zapamätať, nájsť a zabudnúť. Údaje sú v databáze domácnosti, v tabuľkách znalosti a znalosti_clenov.

  kardea_pamat.py sluzba        rozhranie pre Home Assistant na porte 4010, spúšťa ho kardea-pamat.service
  kardea_pamat.py zoznam        všetko zapamätané
  kardea_pamat.py oprav <id>    nové znenie príde na štandardný vstup
  kardea_pamat.py zmaz <id>     alebo zmaz vsetko

Nepotrebuje internet ani účet AI. Heslá, PIN, čísla kariet a rodné čísla odmietne, nech ich pošle hlas, AI alebo človek
z terminálu. Obsah pamäte nikdy nejde do záznamu programu, ani pri chybe: zapíše sa len jej druh.

Veta, ktorú člen povedal zo svojho telefónu, je jeho (stĺpec osoba je jeho účet v Home Assistante). Ostatné sú spoločné.
Hľadá podľa slov. Keď domácnosť dovolila hľadanie podľa významu (Home Assistant to pošle v poli vyznam) a jej účet AI má model
na pamäť, hľadá aj podľa významu: brána modelov z vety vyráta čísla a Qdrant k nim nájde najbližšie vety. V Qdrante sú len
čísla a číslo vety, nikdy jej text. Výpadok brány alebo Qdrantu hľadanie nezdrží o viac než sekundu.

Výstup príkazov je JSON. Kód 0 = v poriadku, 1 = nedá sa to, 2 = chybné použitie, 3 = databáza neodpovedá.
"""
from __future__ import annotations

import hmac
import json
import os
import re
import socketserver
import sys
import threading
import sqlite3
from contextlib import closing, contextmanager
import time
import unicodedata
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 4010
SOCKET = "/run/mysqld/mysqld.sock"
NAJVIAC_ZNAKOV, NAJVIAC_VIET, NAJVIAC_TELO = 500, 5000, 16384
NARAZ = 5                                     # viac nájdených viet si človek z reči nezapamätá
POCITADLO = "/var/lib/kardea-pamat/denne.sqlite3"
_ZAPIS = threading.RLock()                     # dve vety naraz by si nemali vybrať to isté označenie
_DOPLNA = threading.Lock()                    # dopĺňanie podkladov beží vždy len raz
UCET = re.compile(r"[A-Za-z0-9_-]{1,64}")     # číslo člena z overeného členstva

# --- hľadanie podľa významu ---
QDRANT, BRANA = "http://127.0.0.1:6333", "http://127.0.0.1:4000"
MODEL = "kardea-embed"                        # úloha brány pre pamäť, kardea_brana_config.PAMAT
ZBIERKA = "znalosti_"                         # v Qdrante jedna zbierka na model, čísla rôznych modelov sa nedajú porovnať
KLUCE = "/etc/kardea/pamat_kluce"             # pre príkazy človeka; služba ich má v prostredí
CAKAJ_HLADANIE = 1.0                          # sekúnd, dlhšie výpadok hľadanie nezdrží
CAKAJ_DOPLNENIE, CAKAJ_QDRANT = 5, 2          # Home Assistant čaká na odpoveď najviac osem sekúnd
PAUZA, PAUZA_BEZ_UCTU = 60, 600               # sekúnd bez ďalšieho pokusu po výpadku a keď účet AI model na pamäť nemá
DAVKA, ZA_DEN, ZNOVA_PO = 10, 200, 6 * 3600   # viet naraz, najviac viet za deň (strop ceny), nový pokus o vetu po chybe
NAJVIAC_ODPOVED = 8 * 1024 ** 2               # bajtov z brány alebo z Qdrantu
# Od akej podobnosti je veta to isté. Čísla rôznych modelov majú iný rozsah, preto podľa modelu. Prvý, ktorý sedí, platí.
PRAHY = (("mistral", 0.82), ("text-embedding-3", 0.5), ("gemini", 0.72), ("", 0.7))


def bez_diakritiky(text) -> str:
    return "".join(z for z in unicodedata.normalize("NFD", str(text).lower()) if not unicodedata.combining(z))


def cisty(text) -> str:
    """Jeden riadok bez riadiacich znakov, úvodného „že“ a bodky na konci."""
    text = "".join(" " if unicodedata.category(z)[0] == "C" else z for z in unicodedata.normalize("NFC", str(text)))
    return re.sub(r"^(?:že|ze)\s+", "", " ".join(text.split()).strip(" .!,;"), flags=re.I)


# --- čo sa do pamäte nesmie dostať -------------------------------------------------------------

HESLO = re.compile(r"\b(?:hesl\w*|password\w*|pin|pin(?:u|om|y|kod\w*)|puk|puku|cv[vc]2?)\b")
KOD = re.compile(r"\b(?:kod|trezor|alarm|kombinaci)\w*")
RODNE = re.compile(r"\brodn\w+ cisl\w*")
CISLO_KARTY = re.compile(r"\bcisl\w+ (?:\w+ ){0,2}?kart\w*")
CISLICE_SLOVOM = re.compile(r"\b(?:nula|jedn[aoiy]?|jeden|dv[ae]|tri|styri|pat|sest|sedem|osem|devat)\b")
TELEFON = re.compile(r"\b(?:telef|mobil|vola)")
NAHODNE = re.compile(r"(?=\S*[a-z])(?=\S*[A-Z])(?=\S*\d)[A-Za-z0-9+/_=-]{16,}")      # kľúč alebo vygenerované heslo


def _luhn(cislo: str) -> bool:
    sucet = 0
    for i, c in enumerate(reversed(cislo)):
        n = int(c) * (1 + i % 2)
        sucet += n - 9 if n > 9 else n
    return sucet % 10 == 0


def _je_rodne(cislo: str) -> bool:
    """Deväť alebo desať číslic, ktoré začínajú dátumom narodenia a sedí im kontrolný súčet."""
    mesiac, den = int(cislo[2:4]) % 50, int(cislo[4:6])
    if not (1 <= den <= 31 and (1 <= mesiac <= 12 or 21 <= mesiac <= 32)):
        return False
    return int(cislo) % 11 == 0 if len(cislo) == 10 else int(cislo[:2]) < 54


def zakazane(text: str) -> str:
    """Prečo sa text nesmie uložiť: „heslo“, „karta“, „rodne“; prázdne, keď smie. Radšej odmietne o vetu viac."""
    slova, cislic = bez_diakritiky(text), len(re.findall(r"\d", text))
    if HESLO.search(slova) or any(NAHODNE.fullmatch(s) for s in text.split()):
        return "heslo"
    if KOD.search(slova) and (cislic >= 3 or len(CISLICE_SLOVOM.findall(slova)) >= 3):
        return "heslo"
    if RODNE.search(slova) or re.search(r"(?<!\d)\d{6} ?/ ?\d{3,4}(?!\d)", text):
        return "rodne"
    if not TELEFON.search(slova) and any(_je_rodne(a + b) for a, b in re.findall(r"(?<!\d)(\d{6}) ?(\d{3,4})(?!\d)", text)):
        return "rodne"
    for cislo in (re.sub(r"\D", "", c) for c in re.findall(r"\d(?:[ -]?\d)+", text)):
        if len(cislo) in (15, 16) or 13 <= len(cislo) <= 19 and _luhn(cislo):
            return "karta"
    return "karta" if CISLO_KARTY.search(slova) else ""


# --- slová bez tvarov --------------------------------------------------------------------------

PRIPONY = sorted(("iami", "ovia", "iach", "ami", "ach", "och", "ych", "ich", "ovi", "ove", "ova", "ovu", "ovy", "eho", "emu",
                  "ymi", "imi", "mi", "om", "am", "em", "ou", "ov", "ej", "ym", "im", "ia", "iu", "ie", "ii",
                  "a", "e", "i", "o", "u", "y"), key=len, reverse=True)
VYNECHAT = set("a aj ak ako ale asi by ci co do ho i ich je jej jeho k kde ked ktore ktory ktora ku ma maju mam mame mas mate "
               "mi moj moja moje my na nad nam nas nasa nase nasi no o od on ona oni po pod pre pri s sa si so som su sme ste "
               "ta tam te ten tieto to tom toto tu u uz v vam vas vasa vase vo z za ze zo".split())


def kmen(slovo: str) -> str:
    """Slovo bez pádovej koncovky. Nemusí to byť koreň, stačí, že rôzne tvary jedného slova dajú to isté."""
    if re.fullmatch(r"pes|ps(?:a|ovi|om|i|ov|y|och|ami)", slovo):
        return "pes"
    for p in PRIPONY:
        if slovo.endswith(p) and len(slovo) - len(p) >= 3:
            slovo = slovo[:-len(p)]
            break
    # Kotol a kotla, okno a okien, sviečka a sviečok: samohláska pred poslednou spoluhláskou vypadáva.
    return re.sub(r"(?<=..)(?:ie|[eo])([^\Waeiouy\d])$", r"\1", slovo)


def kmene(text: str) -> set:
    return {kmen(s) for s in re.findall(r"[a-z0-9]+", bez_diakritiky(text)) if s not in VYNECHAT}


V_OTAZKE = kmene("dnes zajtra vcera teraz den cas treba chcem chces mozem mozes viem vies povedz pomoz prosim dakujem daj mat "
                 "byt ist vela kolko preco kedy aky aka ake kto komu este uz len bude nejaky nieco nic vsetko dobre rano vecer "
                 "caka cakat zapni vypni doma dom")


def tie_iste_slova(a: str, b: str) -> bool:
    return re.findall(r"[a-z0-9]+", bez_diakritiky(a)) == re.findall(r"[a-z0-9]+", bez_diakritiky(b))


# --- o čom veta je -----------------------------------------------------------------------------

SLOVESA = set("je su bol bola bolo boli bude budu ma maju mame mam lezi lezia stoji stoja visi visia byva byvaju vola volaju "
              "plati patri potrebuje potrebuju musi musia nesmie nesmu chodi chodia zacina konci neznasa nema".split())
NA_MIESTE = set("je su lezi lezia stoji stoja visi visia byva byvaju".split())
MIESTO = set("v vo na pod nad za pri u medzi vedla pred doma dole hore vonku vzadu vpredu tu tam".split())


def _sloveso(text: str) -> int:
    """Poradie prvého slovesa za témou vety, 0, keď ho nepoznáme."""
    return next((i for i, s in enumerate(text.split()[:8]) if i and bez_diakritiky(s) in SLOVESA), 0)


def tema(text: str) -> str:
    slova = text.split()
    return " ".join(slova[:_sloveso(text) or 8])[:140]


def kde_je(text: str) -> bool:
    """Veta hovorí, kde niečo je. Tá istá vec nemôže byť na dvoch miestach, novšia veta preto nahradí staršiu."""
    slova, i = [bez_diakritiky(s) for s in text.split()], _sloveso(text)
    return bool(i) and slova[i] in NA_MIESTE and len(slova) > i + 1 and slova[i + 1] in MIESTO


# --- hľadanie podľa významu --------------------------------------------------------------------

class Vypadok(Exception):
    """Brána modelov alebo Qdrant neodpovedali tak, ako majú. `kod` je kód HTTP, 0 keď neodpovedali vôbec."""

    def __init__(self, kod: int = 0):
        super().__init__(kod)
        self.kod = kod


def zbierka(model: str) -> str:
    return ZBIERKA + re.sub(r"[^a-z0-9]+", "_", model.lower()).strip("_")[:60]


def prah(model: str) -> float:
    return next(p for cast, p in PRAHY if cast in model.lower())


class Vektory:
    """Podklady na hľadanie podľa významu. Bez kľúča k Qdrantu nerobí nič, bez kľúča k bráne len maže."""

    def __init__(self, kluc_qdrant: str = "", kluc_brany: str = "", qdrant: str | None = None, brana: str | None = None):
        self.kluc_qdrant, self.kluc_brany = kluc_qdrant, kluc_brany
        self.qdrant, self.brana = qdrant or QDRANT, brana or BRANA
        self._pauza_do, self._zbierky = 0.0, set()
        # Len vlastný stroj: premenná prostredia s proxy by inak poslala aj túto požiadavku von.
        self._otvor = urllib.request.build_opener(urllib.request.ProxyHandler({})).open

    def _volaj(self, adresa: str, kluc: dict, telo=None, metoda: str = "POST", cas: float = CAKAJ_QDRANT) -> dict:
        ziadost = urllib.request.Request(adresa, None if telo is None else json.dumps(telo).encode(),
                                         {"Content-Type": "application/json", **kluc}, method=metoda)
        try:
            with self._otvor(ziadost, timeout=cas) as o:
                data = o.read(NAJVIAC_ODPOVED + 1)
        except urllib.error.HTTPError as e:
            raise Vypadok(e.code) from None
        except (OSError, ValueError):
            raise Vypadok() from None
        if len(data) > NAJVIAC_ODPOVED:
            raise Vypadok()
        try:
            return json.loads(data or b"{}")
        except ValueError:
            raise Vypadok() from None

    def _q(self, cesta: str, telo=None, metoda: str = "POST", cas: float = CAKAJ_QDRANT) -> dict:
        return self._volaj(self.qdrant + cesta, {"api-key": self.kluc_qdrant}, telo, metoda, cas)

    def cisla(self, texty: list, cas: float) -> tuple:
        """(model, čísla ku každému textu). Texty pri tom odídu k poskytovateľovi účtu AI."""
        d = self._volaj(self.brana + "/v1/embeddings", {"Authorization": "Bearer " + self.kluc_brany},
                        {"model": MODEL, "input": texty}, cas=cas)
        try:
            data = sorted(d["data"], key=lambda x: x["index"])
            cisla = [[float(c) for c in x["embedding"]] for x in data]
            model = str(d.get("model") or MODEL)[:80]
        except (KeyError, TypeError, ValueError):
            raise Vypadok() from None
        if len(cisla) != len(texty) or not all(cisla) or len({len(c) for c in cisla}) != 1:
            raise Vypadok()
        return model, cisla

    # --- Qdrant ---

    def zbierky(self) -> list:
        d = self._q("/collections", metoda="GET")
        return sorted(z["name"] for z in d.get("result", {}).get("collections", []) if str(z.get("name")).startswith(ZBIERKA))

    def _zaloz(self, meno: str, velkost: int) -> bool:
        """Založí zbierku, ktorá ešte nie je. True, keď vznikla teraz."""
        if meno in self._zbierky:
            return False
        try:
            self._q(f"/collections/{meno}", metoda="GET")
            nova = False
        except Vypadok as e:
            if e.kod != 404:
                raise
            self._q(f"/collections/{meno}", {"vectors": {"size": velkost, "distance": "Cosine"}}, "PUT")
            nova = True
        self._zbierky.add(meno)
        return nova

    def uloz(self, model: str, body: dict) -> bool:
        """{číslo vety: čísla}. True, keď zbierka vznikla teraz a čo v nej podľa databázy bolo, v nej nie je."""
        meno, velkost = zbierka(model), len(next(iter(body.values())))
        body = {"points": [{"id": i, "vector": v} for i, v in body.items()]}
        nova = self._zaloz(meno, velkost)
        try:
            self._q(f"/collections/{meno}/points?wait=true", body, "PUT")
        except Vypadok as e:
            if e.kod != 404 or nova:
                raise
            self._zbierky.discard(meno)           # zbierku medzitým zmazal príkaz človeka
            nova = self._zaloz(meno, velkost)
            self._q(f"/collections/{meno}/points?wait=true", body, "PUT")
        return nova

    def najdi(self, text: str, cas: float) -> list:
        """[(podobnosť, číslo vety)] od najbližšej, len nad prahom modelu."""
        koniec = time.monotonic() + cas
        model, (cisla,) = self.cisla([text], cas)
        try:
            d = self._q(f"/collections/{zbierka(model)}/points/query",
                        {"query": cisla, "limit": NARAZ * 2, "score_threshold": prah(model)},
                        cas=max(0.05, koniec - time.monotonic()))
        except Vypadok as e:
            if e.kod == 404:                  # zatiaľ nič spočítané
                return []
            raise
        return [(float(b["score"]), int(b["id"])) for b in d.get("result", {}).get("points", [])]

    def zmaz(self, cisla: list) -> bool:
        """Zmaže vety zo všetkých zbierok. False, keď Qdrant neodpovedal; zmaže ich potom upratanie."""
        if not self.kluc_qdrant or not cisla:
            return True
        try:
            for meno in self.zbierky():
                self._q(f"/collections/{meno}/points/delete?wait=true", {"points": [int(c) for c in cisla]})
            return True
        except Vypadok:
            return False

    def zmaz_vsetko(self) -> bool:
        if not self.kluc_qdrant:
            return True
        try:
            for meno in self.zbierky():
                self._q(f"/collections/{meno}", metoda="DELETE")
                self._zbierky.discard(meno)
            return True
        except Vypadok:
            return False

    def _cisla_v(self, meno: str) -> set:
        cisla, od = set(), None
        for _ in range(NAJVIAC_VIET // 1000 + 2):
            d = self._q(f"/collections/{meno}/points/scroll", {"limit": 1000, "with_payload": False, "with_vector": False,
                                                               **({"offset": od} if od is not None else {})})
            cisla |= {int(b["id"]) for b in d.get("result", {}).get("points", [])}
            od = d.get("result", {}).get("next_page_offset")
            if od is None:
                break
        return cisla

    def uprac(self, maju: dict) -> int:
        """Zmaže, čo v databáze už nie je alebo čo má iný model. `maju` je {model: čísla viet s podkladom}."""
        podla_zbierky: dict = {}
        for model, cisla in maju.items():
            podla_zbierky.setdefault(zbierka(model), set()).update(cisla)
        zmazane = 0
        for meno in self.zbierky():
            navyse = sorted(self._cisla_v(meno) - podla_zbierky.get(meno, set()))
            if navyse:
                self._q(f"/collections/{meno}/points/delete?wait=true", {"points": navyse})
                zmazane += len(navyse)
        return zmazane

    # --- hľadanie so stropom času ---

    def hlada(self) -> bool:
        return bool(self.kluc_qdrant and self.kluc_brany) and time.monotonic() >= self._pauza_do

    def vypadok(self, e: Exception) -> None:
        """Ďalší pokus až po pauze, aby každá otázka nečakala sekundu navyše. Do záznamu ide len druh chyby."""
        kod = getattr(e, "kod", 0)
        self._pauza_do = time.monotonic() + (PAUZA_BEZ_UCTU if kod in (400, 401, 404) else PAUZA)
        print(f"Hľadanie podľa významu teraz nejde ({type(e).__name__}{f' {kod}' if kod else ''}).", file=sys.stderr, flush=True)

    def najdi_do(self, text: str, cas: float = CAKAJ_HLADANIE) -> list:
        """To isté čo najdi(), ale nikdy dlhšie než `cas`. Čo nestihne, je prázdne."""
        if not self.hlada():
            return []
        vysledok: list = []

        def praca():
            try:
                vysledok.extend(self.najdi(text, cas))
            except Exception as e:
                self.vypadok(e)
        vlakno = threading.Thread(target=praca, daemon=True)
        vlakno.start()
        vlakno.join(cas)
        if vlakno.is_alive():
            self.vypadok(TimeoutError())
            return []
        return list(vysledok)


def nacitaj_kluce(cesta: str | None = None) -> tuple:
    """(kľúč Qdrantu, kľúč brány) zo súboru z trezora; prázdne, keď ho niet."""
    try:
        with open(cesta or KLUCE, encoding="utf-8") as f:
            riadky = dict(r.strip().partition("=")[::2] for r in f if "=" in r)
    except OSError:
        return "", ""
    return riadky.get("KARDEA_QDRANT_KLUC", ""), riadky.get("KARDEA_BRANA_KLUC", "")


# --- databáza ----------------------------------------------------------------------------------

def pripoj():
    """Prihlási sa ako ten istý používateľ stroja: služba vidí len pamäť, správca všetko."""
    import pwd

    import pymysql.cursors
    return pymysql.connect(unix_socket=SOCKET, user=pwd.getpwuid(os.geteuid()).pw_name, database="kardea", charset="utf8mb4",
                           autocommit=True, connect_timeout=4, read_timeout=8, write_timeout=8,
                           cursorclass=pymysql.cursors.DictCursor)


def _tabulka(cislo):
    # ID spoločných viet je kladné signed INT. Osobné majú samostatný rozsah aj v Qdrante.
    return "znalosti_clenov" if cislo >= 2147483648 else "znalosti"


class Pamat:
    def __init__(self, spojenie, vyznam: Vektory | None = None, cas=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S")):
        self.db, self.vyznam, self.cas = spojenie, vyznam, cas

    def _sql(self, prikaz: str, *hodnoty):
        with self.db.cursor() as c:
            pocet = c.execute(prikaz, hodnoty)
            return c.fetchall() if prikaz.startswith("SELECT") else pocet

    @contextmanager
    def _zmena(self):
        # Aj správcovský príkaz mimo služby je samostatný proces.
        with _ZAPIS:
            if not type(self.db).__module__.startswith("pymysql."):
                yield  # miestna skúška so SQLite
                return
            if self._sql("SELECT GET_LOCK('kardea.znalosti', 8) AS drzim")[0]["drzim"] != 1:
                raise TimeoutError("Pamäť práve zapisuje.")
            try:
                yield
            finally:
                self._sql("SELECT RELEASE_LOCK('kardea.znalosti') AS pustene")

    def dostupna(self) -> bool:
        """Aj či má databáza stĺpce tejto verzie, bez nich služba nič nenájde."""
        return (not self._sql("SELECT id FROM znalosti WHERE osoba IS NOT NULL LIMIT 1")
                and not self._sql("SELECT id FROM znalosti_clenov WHERE osoba IS NULL OR id<2147483648 LIMIT 1"))

    def vsetko(self) -> list:
        """Od najnovšej vety."""
        return list(self._sql("SELECT id, kluc, hodnota, updated_at, osoba, vektor, vektor_kedy FROM znalosti WHERE osoba IS NULL "
                              "UNION ALL SELECT id, kluc, hodnota, updated_at, osoba, vektor, vektor_kedy "
                              "FROM znalosti_clenov WHERE osoba IS NOT NULL AND id>=2147483648 ORDER BY updated_at DESC, id DESC"))

    def _oznacenie(self, text: str, vety: list) -> str:
        """Stĺpec kluc je jedinečný a databáza v ňom nerozlišuje diakritiku."""
        obsadene, zaklad = {bez_diakritiky(v["kluc"]) for v in vety}, tema(text)
        volne = (f"{zaklad} ({i})" if i > 1 else zaklad for i in range(1, NAJVIAC_VIET + 2))
        return next(k for k in volne if bez_diakritiky(k) not in obsadene)

    def uloz(self, text, id_: int | None = None, ucet: str | None = None, smie=lambda v: True) -> dict:
        """Nová veta, alebo nové znenie vety `id_`, ktorú smie meniť ten, pre koho `smie` platí. `ucet` je stále číslo člena, ktorý ju
        povedal zo svojho telefónu; nová veta je potom jeho."""
        text = cisty(text)
        if not kmene(text) or re.match(r"(?:kde|kam)\b", text, re.I):          # „zapamätaj si, kde sú kľúče“ nehovorí kde
            return {"ok": False, "dovod": "prazdne"}
        if dovod := zakazane(text):
            return {"ok": False, "dovod": dovod}
        if len(text) > NAJVIAC_ZNAKOV:
            return {"ok": False, "dovod": "dlhe"}
        with self._zmena():
            vety = self.vsetko()
            stara = next((v for v in vety if v["id"] == id_ and smie(v)), None)
            if id_ is not None and stara is None:
                return {"ok": False, "dovod": "neznama"}            # cudziu vetu neprezradí ani tým, že existuje
            ine = [v for v in vety if v is not stara]
            if any(tie_iste_slova(v["hodnota"], text) for v in ine if v["osoba"] == (stara["osoba"] if stara else ucet)):
                return {"ok": True, "stav": "zname", "text": text}
            if stara is None and kde_je(text) and (co := kmene(tema(text))):
                stara = next((v for v in vety if v["osoba"] == ucet and kde_je(v["hodnota"]) and kmene(tema(v["hodnota"])) == co), None)
                ine = [v for v in vety if v is not stara]
            if stara:
                # Oprava ostáva tomu, komu veta patrí. Novšie miesto patrí tomu, kto ho povedal.
                osoba = stara["osoba"] if id_ is not None else ucet
                self._sql(f"UPDATE {_tabulka(stara['id'])} SET kluc=%s, hodnota=%s, zdroj='clovek', osoba=%s, vektor=NULL, vektor_kedy=NULL "
                          "WHERE id=%s", self._oznacenie(text, ine), text, osoba, stara["id"])
                if stara["vektor"] and self.vyznam is not None:
                    self.vyznam.zmaz([stara["id"]])             # čo nestihne, zmaže upratanie
                return {"ok": True, "stav": "zmenene", "text": text, "predtym": stara["hodnota"]}
            if len(vety) >= NAJVIAC_VIET:
                return {"ok": False, "dovod": "plno"}
            tabulka = "znalosti" if ucet is None else "znalosti_clenov"
            self._sql(f"INSERT INTO {tabulka} (kluc, hodnota, zdroj, osoba) VALUES (%s, %s, 'clovek', %s)",
                      self._oznacenie(text, vety), text, ucet)
        return {"ok": True, "stav": "nove", "text": text}

    def _blizke(self, co: str, vety: list) -> list:
        """Vety podobné významom, od najbližšej. Prázdne bez súhlasu, bez účtu AI, bez internetu a po sekunde."""
        if self.vyznam is None or not kmene(co):
            return []
        podla_cisla = {v["id"]: v for v in vety if v["vektor"]}
        if not podla_cisla:                           # kým nie je nič spočítané, otázka nikam neodíde
            return []
        return [podla_cisla[c] for _, c in self.vyznam.najdi_do(co) if c in podla_cisla]

    def hladaj(self, co, vyznam: bool = False, ucet=None) -> dict:
        """Vety, v ktorých sú všetky hľadané slová. Keď taká nie je, tie najbližšie s aspoň polovicou slov a `presne` je False.
        S `vyznam` pridá vety s podobným významom; keď podľa slov nič presné nie je, idú prvé a platia za presné."""
        co, vety = cisty(co), self._vidi(ucet)
        chcem = kmene(co)
        zhody = [(len(chcem & kmene(v["hodnota"])), v) for v in vety] if chcem else []
        najviac = max((n for n, _ in zhody), default=0)
        najdene = [v for n, v in zhody if n == najviac] if najviac * 2 >= len(chcem) > 0 else []
        presne = najviac == len(chcem) > 0
        if blizke := self._blizke(co, vety) if vyznam else []:
            najdene = _spoj(najdene, blizke) if presne else _spoj(blizke, najdene)
            presne = True
        return {"ok": True, "presne": presne, **self._von(najdene)}

    def suvisi(self, co, vyznam: bool = False, ucet=None) -> dict:
        """Vety k celej otázke človeka, najprv tie, ktoré majú s ňou spoločné vzácnejšie slová. Slová, ktoré sú v každej otázke,
        sa nerátajú, preto z „čo ma dnes čaká“ nevyjde pol pamäte. S `vyznam` pribudnú za nimi vety s podobným významom."""
        vsetky = self._vidi(ucet)
        chcem = kmene(cisty(co)) - V_OTAZKE
        vety = [(kmene(v["hodnota"]) & chcem, v) for v in vsetky] if chcem else []
        pocet = Counter(k for spolocne, _ in vety for k in spolocne)
        zhody = sorted(((sum(1 / pocet[k] for k in spolocne), v) for spolocne, v in vety if spolocne), key=lambda z: -z[0])
        najdene = [v for _, v in zhody]
        return {"ok": True, **self._von(_spoj(najdene, self._blizke(cisty(co), vsetky)) if vyznam and chcem else najdene)}

    def zoznam(self, ucet=None) -> dict:
        return {"ok": True, **self._von(self._vidi(ucet))}

    def _vidi(self, ucet):
        return [v for v in self.vsetko() if self.jeho(ucet, True)(v)]

    def _von(self, vety: list, najviac: int | None = NARAZ) -> dict:
        return {"pocet": len(vety), "najdene": [{"id": v["id"], "text": v["hodnota"], "kedy": str(v["updated_at"])[:10]}
                                                for v in vety[:najviac]]}

    # --- čo o mne dom vie ---

    @staticmethod
    def jeho(ucet: str, spolocne: bool):
        """Smie s vetou narábať člen s účtom `ucet`? Svoju vždy, spoločnú len so `spolocne`, cudziu nikdy."""
        return lambda v: v["osoba"] == ucet or spolocne and v["osoba"] is None

    def moje(self, ucet: str, spolocne: bool = False) -> dict:
        """Všetko, čo dom vie od tohto člena, a so `spolocne` aj spoločné vety domácnosti. Vety iných členov nikdy."""
        vety = [v for v in self.vsetko() if self.jeho(ucet, spolocne)(v)]
        return {"ok": True, "pocet": len(vety), "najdene": [
            {"id": v["id"], "text": v["hodnota"], "kedy": str(v["updated_at"])[:10], "moje": v["osoba"] == ucet} for v in vety]}

    def zmaz(self, cisla, smie=lambda v: True, *, spolu=False) -> dict:
        """Zmaže vety, ktoré smie. Z Qdrantu hneď; keď neodpovedá, zmaže ich upratanie a odpoveď to povie v `vektory_neskor`."""
        cisla = {int(c) for c in cisla[:NAJVIAC_VIET]}
        with self._zmena():
            ciel = [v["id"] for v in self.vsetko() if v["id"] in cisla and smie(v)]
            if spolu and set(ciel) != cisla:
                return {"ok": True, "zmazane": 0}
            zmazane = sum(self._sql(f"DELETE FROM {_tabulka(c)} WHERE id=%s", c) for c in ciel)
        return {"ok": True, "zmazane": zmazane, **self._zmaz_vektory(ciel)}

    def zmaz_vsetko(self, ucet: str | None = None) -> dict:
        """Celú pamäť, alebo s `ucet` len vety tohto člena; spoločné ostanú."""
        if ucet is not None:
            return self.zmaz([v["id"] for v in self.vsetko() if v["osoba"] == ucet])
        with self._zmena():
            zmazane = self._sql("DELETE FROM znalosti") + self._sql("DELETE FROM znalosti_clenov")
        hotovo = self.vyznam is None or self.vyznam.zmaz_vsetko()
        return {"ok": True, "zmazane": zmazane, **({} if hotovo else {"vektory_neskor": True})}

    def _zmaz_vektory(self, cisla: list) -> dict:
        hotovo = self.vyznam is None or self.vyznam.zmaz(cisla)
        return {} if hotovo else {"vektory_neskor": True}

    # --- podklady na hľadanie podľa významu ---

    def dopln(self, vyznam: bool = False) -> dict:
        """Volá ho Home Assistant každú štvrťhodinu. Z Qdrantu zmaže, čo v databáze už nie je, aj bez súhlasu, lebo nič
        neposiela. So súhlasom spočíta najviac DAVKA viet bez podkladu a za deň najviac ZA_DEN, to je strop ceny."""
        if self.vyznam is None or not self.vyznam.kluc_qdrant or not _DOPLNA.acquire(blocking=False):
            return {"ok": True, "doplnene": 0, "vycistene": 0}
        try:
            vety = self.vsetko()
            maju: dict = {}
            for v in vety:
                if v["vektor"]:
                    maju.setdefault(v["vektor"], set()).add(v["id"])
            vysledok = {"ok": True, "doplnene": 0, "vycistene": self.vyznam.uprac(maju)}
            if vyznam and self.vyznam.hlada():
                vysledok["doplnene"] = self._spocitaj(vety)
            return vysledok
        except Vypadok as e:
            self.vyznam.vypadok(e)
            return {"ok": False, "dovod": "vyznam"}
        finally:
            _DOPLNA.release()

    def _spocitaj(self, vety: list) -> int:
        teraz = self.cas()
        znova = (datetime.strptime(teraz, "%Y-%m-%d %H:%M:%S") - timedelta(seconds=ZNOVA_PO)).strftime("%Y-%m-%d %H:%M:%S")
        cakaju = sorted((v for v in vety if not v["vektor"] and str(v["vektor_kedy"] or "") < znova), key=lambda v: v["id"])
        # Jedna trvalá rezervácia pred volaním modelu. Po chybe sa nevracia.
        if cakaju:
            with closing(sqlite3.connect(POCITADLO, timeout=3)) as pocet, pocet:
                pocet.execute("BEGIN IMMEDIATE")
                pocet.execute("CREATE TABLE IF NOT EXISTS pokusy (den TEXT PRIMARY KEY, n INTEGER NOT NULL)")
                den = teraz[:10]
                pocet.execute("INSERT OR IGNORE INTO pokusy VALUES (?, 0)", (den,))
                dnes, = pocet.execute("SELECT n FROM pokusy WHERE den=?", (den,)).fetchone()
                cakaju = cakaju[:max(0, min(DAVKA, ZA_DEN - dnes))]
                pocet.execute("UPDATE pokusy SET n=n+? WHERE den=?", (len(cakaju), den))
        if not cakaju:
            return 0
        # Pokus sa zapíše skôr, než sa niečo pošle: aj chyba sa ráta do stropu a po reštarte sa nezopakuje hneď.
        for v in cakaju:
            self._sql(f"UPDATE {_tabulka(v['id'])} SET vektor_kedy=%s, updated_at=updated_at WHERE id=%s", teraz, v["id"])
        model, cisla = self.vyznam.cisla([v["hodnota"] for v in cakaju], CAKAJ_DOPLNENIE)
        with self._zmena():
            teraz_platne = {v["id"]: v for v in self.vsetko()}
            body = {v["id"]: c for v, c in zip(cakaju, cisla)
                    if teraz_platne.get(v["id"], {}).get("hodnota") == v["hodnota"]
                    and teraz_platne[v["id"]]["osoba"] == v["osoba"]
                    and str(teraz_platne[v["id"]]["vektor_kedy"]) == teraz}
            if not body:
                return 0
            obnovena = self.vyznam.uloz(model, body)
            for tabulka in ("znalosti", "znalosti_clenov"):
                if obnovena:
                    self._sql(f"UPDATE {tabulka} SET vektor=NULL, updated_at=updated_at WHERE vektor=%s", model)
                self._sql(f"UPDATE {tabulka} SET vektor=NULL, updated_at=updated_at WHERE vektor IS NOT NULL AND vektor<>%s", model)
            hotove = 0
            for i in body:
                if self._sql(f"UPDATE {_tabulka(i)} SET vektor=%s, updated_at=updated_at WHERE id=%s AND hodnota=%s",
                             model, i, teraz_platne[i]["hodnota"]):
                    hotove += 1
                else:
                    self.vyznam.zmaz([i])
            return hotove


def _spoj(prve: list, dalsie: list) -> list:
    """Obe poradia za sebou, každá veta raz."""
    videne = {v["id"] for v in prve}
    return prve + [v for v in dalsie if v["id"] not in videne]


# --- rozhranie pre Home Assistant --------------------------------------------------------------

ZLA = {"ok": False, "dovod": "poziadavka"}


def _ucet(u: dict) -> str | None:
    """Stále číslo člena z overeného členstva, z hlasovej jednotky a z automatizácie prázdny."""
    ucet = u.get("ucet")
    return ucet if isinstance(ucet, str) and UCET.fullmatch(ucet) else None


def _cisla(u: dict) -> list:
    cisla = u.get("id") if isinstance(u.get("id"), list) else []
    return [int(c) for c in cisla if isinstance(c, int) and not isinstance(c, bool) or isinstance(c, str) and c.isdigit()]


def _zmaz(p: Pamat, u: dict) -> dict:
    """Bez účtu zmaže, čo potvrdil človek hlasom. S účtom len vety tohto člena a so `spolocne` aj spoločné; „vsetko“ sú len
    jeho vlastné."""
    if "ucet" not in u:
        return p.zmaz(_cisla(u), p.jeho(None, True))
    if (ucet := _ucet(u)) is None:
        return ZLA
    return p.zmaz_vsetko(ucet) if u.get("id") == "vsetko" else p.zmaz(_cisla(u), p.jeho(ucet, u.get("spolocne") is True), spolu=True)


def _oprav(p: Pamat, u: dict) -> dict:
    ucet, cislo = _ucet(u), u.get("id")
    if ucet is None or not isinstance(cislo, int) or isinstance(cislo, bool):
        return ZLA
    return p.uloz(u.get("text", ""), cislo, smie=p.jeho(ucet, u.get("spolocne") is True))


def _moje(p: Pamat, u: dict) -> dict:
    ucet = _ucet(u)
    return p.moje(ucet, u.get("spolocne") is True) if ucet else ZLA


POVELY = {"uloz": lambda p, u: p.uloz(u.get("text", ""), ucet=_ucet(u)),
          "hladaj": lambda p, u: p.hladaj(u.get("co", ""), u.get("vyznam") is True, _ucet(u)),
          "suvisi": lambda p, u: p.suvisi(u.get("co", ""), u.get("vyznam") is True, _ucet(u)),
          "zoznam": lambda p, u: p.zoznam(_ucet(u)), "zmaz": _zmaz, "moje": _moje, "oprav": _oprav,
          "dopln": lambda p, u: p.dopln(u.get("vyznam") is True)}


class Rozhranie(BaseHTTPRequestHandler):
    """Token je v prostredí služby. Zo siete sa sem dostane len Home Assistant, stráži to redimo-domov-brana.service."""
    server_version, sys_version, timeout = "RedimoDomov", "", 10
    token, pripoj, vyznam = "", staticmethod(pripoj), None

    def log_message(self, *_):
        """Do záznamu nejde nič, v ceste ani v tele by mohol byť obsah pamäte."""

    def _odpovedz(self, kod: int, data: dict) -> None:
        telo = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(kod)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(telo)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(telo)

    def _s_pamatou(self, praca) -> dict:
        try:
            db = self.pripoj()
            try:
                return praca(Pamat(db, self.vyznam))
            finally:
                db.close()
        except Exception as e:                # text chyby databázy obsahuje príkaz aj s hodnotami
            print(f"Pamäť sa nedala použiť ({type(e).__name__}).", file=sys.stderr, flush=True)
            return {"ok": False, "dovod": "databaza"}

    def do_GET(self):
        """Zdravie pre kontrolu kroku: databáza odpovedá. Bez tokenu, lebo o obsahu nič nehovorí."""
        if self.path != "/zdravie":
            return self._odpovedz(404, {"ok": False})
        stav = self._s_pamatou(lambda p: {"ok": p.dostupna()})
        self._odpovedz(200 if stav["ok"] else 503, {"ok": stav["ok"]})

    def do_POST(self):
        """Odpovie vždy kódom 200. Pri inom by Home Assistant celý obsah požiadavky zapísal do svojho záznamu."""
        self._odpovedz(200, self._vybav())

    def _vybav(self) -> dict:
        dlzka = self.headers.get("Content-Length", "")
        if not dlzka.isdigit() or int(dlzka) > NAJVIAC_TELO:
            return {"ok": False, "dovod": "poziadavka"}
        telo = self.rfile.read(int(dlzka))
        hlasi_sa = self.headers.get("Authorization", "").encode()
        if not self.token or not hmac.compare_digest(hlasi_sa, b"Bearer " + self.token.encode()):
            return {"ok": False, "dovod": "pristup"}
        try:
            cesta = self.path.strip("/")
            osobna = cesta.startswith("clen-v1/")
            povel, udaje = POVELY[cesta.removeprefix("clen-v1/")], json.loads(telo or b"{}")
            if not isinstance(udaje, dict):
                raise ValueError
        except (KeyError, ValueError):
            return {"ok": False, "dovod": "poziadavka"}
        # Iba vnútorná obsluha integrácie odvodí účet zo skutočného kontextu.
        # Pôvodný verejný rest_command nemôže nastaviť tieto hlavičky.
        ucet = self.headers.get("X-Domov-Clen", "")
        for pole in ("ucet", "spolocne", "vyznam"):
            udaje.pop(pole, None)
        if bool(ucet) != osobna:
            return ZLA
        if ucet:
            if not UCET.fullmatch(ucet):
                return ZLA
            udaje.update(ucet=ucet, spolocne=self.headers.get("X-Domov-Spolocne") == "1")
        udaje["vyznam"] = self.headers.get("X-Domov-Vyznam") == "1"
        return self._s_pamatou(lambda p: povel(p, udaje))


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        """HTTPServer tu hľadá meno stroja v DNS a bez internetu by tým zdržal štart služby."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def sluzba() -> int:
    Rozhranie.token = os.environ.pop("KARDEA_PAMAT_TOKEN", "")
    if not Rozhranie.token:
        print("Služba nemá token z trezora. Spustite krok 07-pamat.", file=sys.stderr)
        return 1
    # Bez kľúčov hľadá len podľa slov. Jedna inštancia pre všetky požiadavky, aby si pamätala výpadok a zbierky.
    Rozhranie.vyznam = Vektory(os.environ.pop("KARDEA_QDRANT_KLUC", ""), os.environ.pop("KARDEA_BRANA_KLUC", ""))
    Server(("0.0.0.0", PORT), Rozhranie).serve_forever()
    return 0


# --- príkazy pre človeka -----------------------------------------------------------------------

def prikaz(argv: list, pamat: Pamat) -> dict | None:
    """Výsledok príkazu, None pri chybnom použití."""
    if argv == ["zoznam"]:
        vety = pamat.vsetko()
        return {"ok": True, **pamat._von(vety, None)}
    if len(argv) == 2 and argv[1].isdigit() and argv[0] in ("oprav", "zmaz"):
        if argv[0] == "oprav":
            return pamat.uloz(sys.stdin.read(NAJVIAC_TELO), int(argv[1]))
        v = pamat.zmaz([argv[1]])
        return v if v["zmazane"] else {"ok": False, "dovod": "neznama"}
    return pamat.zmaz_vsetko() if argv == ["zmaz", "vsetko"] else None


def main(argv: list) -> int:
    if argv == ["sluzba"]:
        return sluzba()
    try:
        # Kľúče sú tu len na mazanie z Qdrantu, príkaz človeka nič nepočíta ani neposiela.
        v = prikaz(argv, Pamat(pripoj(), Vektory(nacitaj_kluce()[0])))
    except Exception as e:
        print(f"Databáza domácnosti neodpovedá ({type(e).__name__}). Na stroji mozog pozrite journalctl -u mariadb.",
              file=sys.stderr)
        return 3
    if v is None:
        print("Použitie: kardea_pamat.py sluzba | zoznam | oprav <id> | zmaz <id>|vsetko", file=sys.stderr)
        return 2
    print(json.dumps(v, ensure_ascii=False, indent=1))
    return 0 if v["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
