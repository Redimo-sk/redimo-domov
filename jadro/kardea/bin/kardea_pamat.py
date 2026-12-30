#!/usr/bin/env python3
"""Pamäť domácnosti: čo si má asistentka zapamätať, nájsť a zabudnúť. Údaje sú v databáze domácnosti, v tabuľke znalosti.

  kardea_pamat.py sluzba        rozhranie pre Home Assistant na porte 4010, spúšťa ho kardea-pamat.service
  kardea_pamat.py zoznam        všetko zapamätané
  kardea_pamat.py oprav <id>    nové znenie príde na štandardný vstup
  kardea_pamat.py zmaz <id>     alebo zmaz vsetko

Nepotrebuje internet ani účet AI. Heslá, PIN, čísla kariet a rodné čísla odmietne, nech ich pošle hlas, AI alebo človek
z terminálu. Obsah pamäte nikdy nejde do záznamu programu, ani pri chybe: zapíše sa len jej druh.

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
import unicodedata
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 4010
SOCKET = "/run/mysqld/mysqld.sock"
NAJVIAC_ZNAKOV, NAJVIAC_VIET, NAJVIAC_TELO = 500, 5000, 16384
NARAZ = 5                                     # viac nájdených viet si človek z reči nezapamätá
_ZAPIS = threading.Lock()                     # dve vety naraz by si nemali vybrať to isté označenie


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


# --- databáza ----------------------------------------------------------------------------------

def pripoj():
    """Prihlási sa ako ten istý používateľ stroja: služba vidí len pamäť, správca všetko."""
    import pwd

    import pymysql.cursors
    return pymysql.connect(unix_socket=SOCKET, user=pwd.getpwuid(os.geteuid()).pw_name, database="kardea", charset="utf8mb4",
                           autocommit=True, connect_timeout=4, read_timeout=8, write_timeout=8,
                           cursorclass=pymysql.cursors.DictCursor)


class Pamat:
    def __init__(self, spojenie):
        self.db = spojenie

    def _sql(self, prikaz: str, *hodnoty):
        with self.db.cursor() as c:
            pocet = c.execute(prikaz, hodnoty)
            return c.fetchall() if prikaz.startswith("SELECT") else pocet

    def dostupna(self) -> bool:
        return self._sql("SELECT id FROM znalosti LIMIT 1") is not None

    def vsetko(self) -> list:
        """Od najnovšej vety."""
        return list(self._sql("SELECT id, kluc, hodnota, updated_at FROM znalosti ORDER BY updated_at DESC, id DESC"))

    def _oznacenie(self, text: str, vety: list) -> str:
        """Stĺpec kluc je jedinečný a databáza v ňom nerozlišuje diakritiku."""
        obsadene, zaklad = {bez_diakritiky(v["kluc"]) for v in vety}, tema(text)
        volne = (f"{zaklad} ({i})" if i > 1 else zaklad for i in range(1, NAJVIAC_VIET + 2))
        return next(k for k in volne if bez_diakritiky(k) not in obsadene)

    def uloz(self, text, id_: int | None = None) -> dict:
        """Nová veta, alebo nové znenie vety `id_`."""
        text = cisty(text)
        if not kmene(text) or re.match(r"(?:kde|kam)\b", text, re.I):          # „zapamätaj si, kde sú kľúče“ nehovorí kde
            return {"ok": False, "dovod": "prazdne"}
        if dovod := zakazane(text):
            return {"ok": False, "dovod": dovod}
        if len(text) > NAJVIAC_ZNAKOV:
            return {"ok": False, "dovod": "dlhe"}
        with _ZAPIS:
            vety = self.vsetko()
            stara = next((v for v in vety if v["id"] == id_), None)
            if id_ is not None and stara is None:
                return {"ok": False, "dovod": "neznama"}
            ine = [v for v in vety if v is not stara]
            if any(tie_iste_slova(v["hodnota"], text) for v in ine):
                return {"ok": True, "stav": "zname", "text": text}
            if stara is None and kde_je(text) and (co := kmene(tema(text))):
                stara = next((v for v in vety if kde_je(v["hodnota"]) and kmene(tema(v["hodnota"])) == co), None)
                ine = [v for v in vety if v is not stara]
            if stara:
                self._sql("UPDATE znalosti SET kluc=%s, hodnota=%s, zdroj='clovek' WHERE id=%s",
                          self._oznacenie(text, ine), text, stara["id"])
                return {"ok": True, "stav": "zmenene", "text": text, "predtym": stara["hodnota"]}
            if len(vety) >= NAJVIAC_VIET:
                return {"ok": False, "dovod": "plno"}
            self._sql("INSERT INTO znalosti (kluc, hodnota, zdroj) VALUES (%s, %s, 'clovek')", self._oznacenie(text, vety), text)
        return {"ok": True, "stav": "nove", "text": text}

    def hladaj(self, co) -> dict:
        """Vety, v ktorých sú všetky hľadané slová. Keď taká nie je, tie najbližšie s aspoň polovicou slov a `presne` je False."""
        chcem = kmene(cisty(co))
        zhody = [(len(chcem & kmene(v["hodnota"])), v) for v in self.vsetko()] if chcem else []
        najviac = max((n for n, _ in zhody), default=0)
        najdene = [v for n, v in zhody if n == najviac] if najviac * 2 >= len(chcem) > 0 else []
        return {"ok": True, "presne": najviac == len(chcem) > 0, **self._von(najdene)}

    def suvisi(self, co) -> dict:
        """Vety k celej otázke človeka, najprv tie, ktoré majú s ňou spoločné vzácnejšie slová. Slová, ktoré sú v každej otázke,
        sa nerátajú, preto z „čo ma dnes čaká“ nevyjde pol pamäte."""
        chcem = kmene(cisty(co)) - V_OTAZKE
        vety = [(kmene(v["hodnota"]) & chcem, v) for v in self.vsetko()] if chcem else []
        pocet = Counter(k for spolocne, _ in vety for k in spolocne)
        zhody = sorted(((sum(1 / pocet[k] for k in spolocne), v) for spolocne, v in vety if spolocne), key=lambda z: -z[0])
        return {"ok": True, **self._von([v for _, v in zhody])}

    def zoznam(self) -> dict:
        return {"ok": True, **self._von(self.vsetko())}

    def _von(self, vety: list, najviac: int | None = NARAZ) -> dict:
        return {"pocet": len(vety), "najdene": [{"id": v["id"], "text": v["hodnota"], "kedy": str(v["updated_at"])[:10]}
                                                for v in vety[:najviac]]}

    def zmaz(self, cisla) -> dict:
        cisla = [int(c) for c in cisla][:NAJVIAC_VIET]
        with _ZAPIS:
            return {"ok": True, "zmazane": sum(self._sql("DELETE FROM znalosti WHERE id=%s", c) for c in cisla)}

    def zmaz_vsetko(self) -> dict:
        with _ZAPIS:
            return {"ok": True, "zmazane": self._sql("DELETE FROM znalosti")}


# --- rozhranie pre Home Assistant --------------------------------------------------------------

POVELY = {"uloz": lambda p, u: p.uloz(u.get("text", "")), "hladaj": lambda p, u: p.hladaj(u.get("co", "")),
          "suvisi": lambda p, u: p.suvisi(u.get("co", "")),
          "zoznam": lambda p, u: p.zoznam(), "zmaz": lambda p, u: p.zmaz(u.get("id") or [])}


class Rozhranie(BaseHTTPRequestHandler):
    """Token je v prostredí služby. Zo siete sa sem dostane len Home Assistant, stráži to redimo-domov-brana.service."""
    server_version, sys_version, timeout = "RedimoDomov", "", 10
    token, pripoj = "", staticmethod(pripoj)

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
                return praca(Pamat(db))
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
            povel, udaje = POVELY[self.path.strip("/")], json.loads(telo or b"{}")
            if not isinstance(udaje, dict):
                raise ValueError
        except (KeyError, ValueError):
            return {"ok": False, "dovod": "poziadavka"}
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
        v = prikaz(argv, Pamat(pripoj()))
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
