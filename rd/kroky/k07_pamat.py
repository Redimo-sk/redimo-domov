"""Krok 07-pamat: asistentka si zapamätá, o čo ju človek požiada, a pripomenie, na čo ju požiada.

Na stroji mozog nasadí službu pamäte (kardea_pamat.py) s vlastným používateľom, ktorý v databáze vidí len pamäť. Token,
ktorým sa jej hlási Home Assistant, vytvorí trezor a krok ho nevidí. V Home Assistante založí zoznam pripomienok. Vety
a pripomínanie doň prinesie modul pamat v kroku 09-moduly.

Nepotrebuje internet ani účet AI. Vypnutý modul službu zastaví, čo si asistentka pamätá, ostane v databáze.
"""
from __future__ import annotations

import json

from rd.kroky import Krok, Zistenie, pozri_zaznam
from rd.kroky.k02_mozog import LOOPBACK, REPO, rozbor_ss_ltnh, schema_verzie
from rd.kroky.k03_trezor import SPUSTAC, nahrad_subor, nasad_mapu
from rd.kroky.k04_ha import nastav, rozbor_zisteni
from rd.kroky.k05_ucty import SIET, novsie_tajomstvo
from rd.kroky.k06_domacnost import PROFIL
from rd.stroj import ChybaPrikazu

PROGRAM = "/opt/kardea/bin/kardea_pamat.py"
PRIPOMIENKY = "/opt/kardea/bin/kardea_ha_pripomienky.py"
PROGRAMY = ("kardea_pamat.py", "kardea_ha_pripomienky.py", "kardea_ha_priprava.py", "kardea_brana_siet.py", "kardea_domacnost.py")
# Meno súboru nesmie končiť na .env: každý taký novší súbor berie krok 05-ucty za nový kľúč účtu AI.
POUZIVATEL, TREZOR_KLUC, SABLONA = "kardea-pamat", "KARDEA_PAMAT_TOKEN", "pamat_token"
SLUZBA = "kardea-pamat.service"
JEDNOTKY = ("redimo-domov-brana.service", SLUZBA)      # ochrana portu je prvá, služba ju vyžaduje
PORT = 4010
ZDRAVIE = f"http://127.0.0.1:{PORT}/zdravie"
OTAZKA_PRAV = f"SELECT Host,Db,Table_name,Table_priv FROM tables_priv WHERE User='{POUZIVATEL}'"
PRAVA = (f"CREATE USER IF NOT EXISTS '{POUZIVATEL}'@'localhost' IDENTIFIED VIA unix_socket;\n"
         f"GRANT SELECT, INSERT, UPDATE, DELETE ON kardea.znalosti TO '{POUZIVATEL}'@'localhost';\n"
         f"GRANT SELECT, INSERT, UPDATE, DELETE ON kardea.znalosti_clenov TO '{POUZIVATEL}'@'localhost';\n")

SCHEMA, SCHEMA_VERZIA = REPO / "schema" / "013_pamat_osoba.sql", 13
VERZIE = ["mariadb", "kardea", "-N", "-B", "-e", "SELECT verzia FROM rd_schema"]
# Prečo sa oprava alebo zmazanie nedá, slovami pre človeka.
DOVODY = {
    "krok": "Pamäť ešte nie je nasadená. Spustite bin/domov sprav 07-pamat.",
    "databaza": f"Databáza domácnosti neodpovedá, {pozri_zaznam('mozog', 'mariadb')}.",
    "neznama": "Také číslo v pamäti nie je. Čísla vypíše bin/domov pamat.",
    "prazdne": "Nové znenie chýba, nič sa nezmenilo.", "dlhe": "Veta môže mať najviac 500 znakov, nič sa nezmenilo.",
    **dict.fromkeys(("heslo", "karta", "rodne"),
                    "Heslá, kódy, čísla kariet a rodné čísla sa do pamäte neukladajú, nič sa nezmenilo.")}
VYPNUTA = "Pamäť je vypnutá. Čo si asistentka zapamätala predtým, ostalo v databáze."
RADA = "Spustite krok 07-pamat."


class Pamat(Krok):
    id = "07-pamat"
    nazov = "Pamäť a pripomienky"
    zavisi = ("05-ucty", "06-domacnost")

    # --- čítanie stavu ---------------------------------------------------------

    def _zapnuta(self, s) -> bool:
        try:
            return json.loads(s.citaj(f"{PROFIL}/domacnost.json"))["moduly"].get("pamat") is True
        except (OSError, ChybaPrikazu, ValueError, KeyError, TypeError, AttributeError):
            raise ChybaPrikazu("Profil domácnosti chýba alebo sa nedá prečítať. Spustite krok 06-domacnost.") from None

    def _sluzba(self, s, otazka: str) -> str:
        return s.spusti(["systemctl", otazka, SLUZBA], over=False, cita=True).text.strip()

    def _databaza_je(self, s) -> bool:
        out = s.spusti(["mariadb", "mysql", "-N", "-B", "-e", OTAZKA_PRAV], over=False, cita=True)
        if out.kod:
            return False
        # Iba jednoduchý SELECT povolený v len_cita. Nepripočítať grant z iného hostiteľa alebo databázy.
        chyba = {"znalosti", "znalosti_clenov"}
        for riadok in out.text.splitlines():
            polia = riadok.split("\t")
            if len(polia) != 4 or polia[:2] != ["localhost", "kardea"]:
                continue
            if {"Select", "Insert", "Update", "Delete"} <= set(polia[3].split(",")):
                chyba.discard(polia[2])
        return not chyba

    # --- kontrola (len číta) -------------------------------------------------

    def over(self, k) -> list[Zistenie]:
        s = k.stroje.get("mozog")
        if s is None:
            return [Zistenie(False, "Stroj mozog nie je zapojený.", "Najprv dokončite krok 01-stroje.")]
        try:
            zapnuta = self._zapnuta(s)
        except ChybaPrikazu as e:
            return [Zistenie(False, str(e), "Opravte príčinu a spustite kontrolu znova.")]
        bezi = self._sluzba(s, "is-active") == "active"
        if not zapnuta:
            stoji = not bezi and self._sluzba(s, "is-enabled") != "enabled"
            return [Zistenie(True, VYPNUTA), *([] if stoji else [
                Zistenie(False, "Služba pamäte je ešte zapnutá, hoci modul pamat je vypnutý.", RADA)])]
        if not bezi or not self._databaza_je(s):
            return [Zistenie(False, "Pamäť na stroji mozog ešte nebeží.",
                             f"{RADA} Ak nepomôže, {pozri_zaznam('mozog', SLUZBA)}.")]
        out = s.spusti(["curl", "-sS", "-m", "5", "-o", "/dev/null", "-w", "%{http_code}", ZDRAVIE], over=False, cita=True)
        odpoveda = out.kod == 0 and out.text.strip() == "200"
        z = [Zistenie(odpoveda, "Pamäť odpovedá a k databáze sa dostane." if odpoveda
                      else "Služba pamäte beží, ale k databáze sa nedostane.",
                      f"{RADA} Ak nepomôže, {pozri_zaznam('mozog', SLUZBA, 'mariadb')}.")]
        if novsie_tajomstvo(s, SLUZBA, SABLONA):
            z.append(Zistenie(False, "Token v trezore je novší než bežiaca služba pamäte.", RADA))
        adresy = rozbor_ss_ltnh(s.spusti(["ss", "-ltnH"], cita=True).text).get(PORT, set())
        chranena = adresy <= LOOPBACK or s.spusti([SIET, "over"], over=False, cita=True).kod == 0
        z.append(Zistenie(chranena, "Zo siete sa k pamäti dostane najviac Home Assistant." if chranena
                          else "Pamäť je dostupná zo siete a jej ochrana neplatí.", RADA))
        return [*z, *rozbor_zisteni(s.spusti([PRIPOMIENKY, "over"], cas=120, over=False, cita=True).text,
                                    "Zoznam pripomienok v Home Assistante sa nedá skontrolovať.", RADA)]

    # --- vykonanie (opakovateľné) --------------------------------------------

    def sprav(self, k) -> None:
        s = k.stroje["mozog"]
        if not self._zapnuta(s):
            self._zastav(s)
            k.zapis(VYPNUTA)
            return
        zmena = self._programy(s)
        # Pripomienky a pamäť na sebe nezávisia. Porucha jednej nesmie zdržať druhú, povie sa až na konci.
        k.zapis("Zakladám v Home Assistante zoznam pripomienok.")
        chyby = self._nastav(s, PRIPOMIENKY, 2100, "Zoznam pripomienok sa nepodarilo založiť.")
        if SCHEMA_VERZIA not in schema_verzie(s.spusti(VERZIE, over=False, cita=True).text):
            s.spusti(["mariadb", "kardea"], vstup=SCHEMA.read_text(encoding="utf-8"), cas=300)
        if not self._databaza_je(s):
            s.spusti(["mariadb"], vstup=PRAVA, cas=60)
        # Token vytvorí trezor sám a existujúci nemení.
        s.spusti([SPUSTAC, "generuj", TREZOR_KLUC])
        s.spusti([SPUSTAC, "napln"])
        zmena |= self._jednotky(s)
        bez_ochrany = self._nastav(s, SIET, 120, "Ochrana pamäte v sieti sa nenastavila.")
        if not bez_ochrany:
            self._spusti(s, zmena)
        if chyby + bez_ochrany:
            raise ChybaPrikazu(" ".join(chyby + bez_ochrany))

    def _programy(self, s) -> bool:
        """Vráti, či sa zmenil program služby. Ostatné sa púšťajú až na povel."""
        if s.spusti(["id", POUZIVATEL], over=False, cita=True).kod != 0:
            s.spusti(["useradd", "--system", "--no-create-home", "--shell", "/usr/sbin/nologin", POUZIVATEL])
        bin_ = REPO / "jadro" / "kardea" / "bin"
        zmenene = [m for m in PROGRAMY if nahrad_subor(s, bin_ / m, f"/opt/kardea/bin/{m}", 0o755)]
        nasad_mapu(s)
        return "kardea_pamat.py" in zmenene

    def _jednotky(self, s) -> bool:
        zmena = [nahrad_subor(s, REPO / "instalacia" / "mozog" / "systemd" / j, f"/etc/systemd/system/{j}", 0o644)
                 for j in JEDNOTKY]
        if any(zmena):
            s.spusti(["systemctl", "daemon-reload"])
        return zmena[-1]

    def _spusti(self, s, zmena: bool) -> None:
        if self._sluzba(s, "is-enabled") != "enabled":
            s.spusti(["systemctl", "enable", SLUZBA])
        if zmena or self._sluzba(s, "is-active") != "active" or novsie_tajomstvo(s, SLUZBA, SABLONA):
            s.spusti(["systemctl", "restart", SLUZBA])
            # Počká, kým odpovie, aby kontrola hneď po kroku nenarazila na štartujúcu službu.
            s.spusti(["curl", "-sS", "-o", "/dev/null", "--retry", "15", "--retry-delay", "1", "--retry-connrefused",
                      "--max-time", "5", ZDRAVIE], cas=60, over=False)

    def _nastav(self, s, program: str, cas: int, co: str) -> list:
        """Vety o tom, čo sa nepodarilo; prázdny zoznam, keď je všetko nastavené."""
        return [f"{z.co} {z.rada}" for z in nastav(s, [program, "nastav"], cas, co, RADA)]

    def _zastav(self, s) -> None:
        if self._sluzba(s, "is-active") in ("active", "activating"):
            s.spusti(["systemctl", "stop", SLUZBA])
        if self._sluzba(s, "is-enabled") == "enabled":
            s.spusti(["systemctl", "disable", SLUZBA])

    # --- príkaz bin/domov pamat -------------------------------------------------

    def program(self, k, *argumenty, vstup: str | None = None) -> tuple[int, dict]:
        """Vypíše, opraví alebo zmaže, čo si asistentka pamätá. Vráti (kód, odpoveď programu)."""
        s = k.stroje.get("mozog")
        if s is None or s.spusti(["test", "-f", PROGRAM], over=False, cita=True).kod != 0:
            return 1, {"dovod": "krok"}
        out = s.spusti(["python3", "-I", PROGRAM, *argumenty], vstup=vstup, over=False)
        try:
            return out.kod, json.loads(out.text)
        except ValueError:
            return out.kod or 1, {"dovod": "databaza"}

    def popis(self, v: dict) -> str:
        """Odpoveď programu vetami pre človeka."""
        if "dovod" in v:
            return DOVODY.get(v["dovod"], DOVODY["databaza"])
        if "najdene" in v:
            vety = [f"{x['id']:>5}  {x['text']}  ({x['kedy']})" for x in v["najdene"]]
            return "\n".join(vety) or "Asistentka si zatiaľ nepamätá nič."
        if "zmazane" in v:
            neskor = " Qdrant neodpovedal, z hľadania podľa významu to zmizne do štvrť hodiny." if v.get("vektory_neskor") else ""
            return f"Zmazané: {v['zmazane']}.{neskor}"
        return f"Zapísané: {v['text']}."


KROK = Pamat()
