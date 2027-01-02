"""Žiadosti o potvrdenie človekom: čo sa smie žiadať, ktoré zariadenie to je a kto to smie potvrdiť.

Tie isté čakajúce žiadosti používajú citlivé zariadenia aj zmeny členov a domácej skupiny (clenovia.py), každé zvlášť.

Čistá časť bez Home Assistanta. Hodiny a náhoda prichádzajú zvonka, preto sa dá celá odskúšať.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

try:                                            # v integrácii je súčasťou balíka, v testoch stojí samostatne
    from .triedenie import BEZNE, DRUHY, NEISTE, Dom, _norm
except ImportError:
    from triedenie import BEZNE, DRUHY, NEISTE, Dom, _norm

S_POTVRDENIM = {"odomkni": "Odomknúť", "otvor": "Otvoriť", "vypni_alarm": "Vypnúť alarm", "zapni_ohrev": "Zapnúť"}
BEZ_POTVRDENIA = {"zamkni": "Zamknúť", "zapni_alarm": "Zapnúť alarm", "zatvor": "Zatvoriť", "vypni_ohrev": "Vypnúť"}
# Polievanie potvrdzuje človek tiež. Či sa teraz smie (zima, porucha) a čo presne potečie, vie len modul závlaha. Cieľom žiadosti
# je preto jeho skript, ktorý si to tesne pred pustením vody overí znova.
POLEJ = "polej"
ZAVLAHA_ZIADOST, ZAVLAHA_PUSTI = "redimo_domov_zavlaha_ziadost", "redimo_domov_zavlaha_pusti_vodu"
# Citlivý povel pripojenej služby (sluzby.py). Či ho služba ešte ponúka, overí tesne pred odoslaním jej časť integrácie.
SLUZBA = "sluzba"
AKCIE = {**S_POTVRDENIM, **BEZ_POTVRDENIA, POLEJ: "Poliať záhradu", SLUZBA: "Služba"}

PLATNOST = 60                                   # sekúnd; pri zariadeniach viac nedovoľujú pravidlá produktu
NAJVIAC_CAKA = 3
NAJVIAC_ZA_OKNO, OKNO = 5, 600
PREDPONA = "REDIMO_DOMOV_"

POSLANA = "Posielam žiadosť do telefónu, potvrďte ju do minúty."          # či príde, ešte nevieme
POSLANA_TLACIDLO = "Poviem pri tlačidle, o čo ide, a potom ním žiadosť do minúty potvrďte."
NIKTO = "Nikto nemá telefón ani tlačidlo na potvrdenie, urobte to ručne."
NEDORUCENA = "Žiadosť sa do telefónu nepodarilo poslať, urobte to, prosím, ručne."
NEDORUCENA_TLACIDLO = "Žiadosť sa do telefónu nepodarilo poslať, potvrďte ju, prosím, tlačidlom."
NEPOTVRDENA = "Nikto to nepotvrdil, preto som nič neurobila."
NEPOVOLENE = "Toto hlasom neovládam. Povoliť to môže správca v nastavení domácnosti."
KOD = "Pýta si kód, urobte to na ňom."
NESMIE = "Na toto v tejto domácnosti nemáte právo. Požiadajte jej správcu."
PLYN = "Plyn sa hlasom otvoriť nedá, urobte to ručne."
RUCNE = "Toto na diaľku spoľahlivo urobiť neviem, urobte to ručne."
ZAVLAHA = "Okruh závlahy samostatne neotváram, voda by nemala koniec. Povedzte: polej záhradu."
ZAVLAHA_NEVIEM = "Neviem, či sa závlaha spustila. Skontrolujte ju, prosím."
NEISTY_STAV = "Neviem, v akom je to teraz stave, preto to urobte ručne."
ZMENA = "Zariadenie alebo jeho povolenie sa medzitým zmenilo, preto som nič neurobila."
NEPOSUDENE = "Teraz neviem posúdiť, čo by sa stalo, preto to urobte ručne."

CAKA, VYKONAVA = "čaká", "vykonáva sa"          # výsledok v zázname, kým nie je konečný

DRUH_AKCIE = {"odomkni": {"zamky"}, "zamkni": {"zamky"}, "otvor": {"zamky", "brany", "ventily"},
              "zatvor": {"brany", "ventily"}, "vypni_alarm": {"alarm"}, "zapni_alarm": {"alarm"},
              "zapni_ohrev": {"ohrev"}, "vypni_ohrev": {"ohrev"}}
DOMENY_AKCIE = {"odomkni": {"lock"}, "zamkni": {"lock"}, "otvor": {"lock", "cover", "valve"}, "zatvor": {"cover", "valve"},
                "vypni_alarm": {"alarm_control_panel"}, "zapni_alarm": {"alarm_control_panel"},
                "zapni_ohrev": {"water_heater", "climate", "switch"}, "vypni_ohrev": {"water_heater", "climate", "switch"}}
# Tlačidlo, scéna či skript nevie, či sa niečo naozaj otvorilo. Hovorí sa o nich, ale nespúšťajú sa.
NEPRIAME = {"button", "input_button", "input_boolean", "switch", "scene", "script", "group"}

# Službu treba vedieť vykonať (bit vo vlastnostiach) a potom podľa stavu zistiť, či sa to podarilo.
VLASTNOST = {"cover.open_cover": 1, "cover.close_cover": 2, "valve.open_valve": 1, "valve.close_valve": 2,
             "water_heater.turn_on": 8, "water_heater.turn_off": 8, "climate.turn_on": 256, "climate.turn_off": 128}
HOTOVO = {"lock.unlock": {"unlocked", "unlocking", "open", "opening"}, "lock.open": {"open", "opening"},
          "lock.lock": {"locked", "locking"}, "cover.open_cover": {"open", "opening"},
          "cover.close_cover": {"closed", "closing"}, "valve.open_valve": {"open", "opening"},
          "valve.close_valve": {"closed", "closing"}, "alarm_control_panel.alarm_disarm": {"disarmed"}}
NEZNAME = {"unavailable", "unknown", "jammed"}
STAVY = {"locked": "zamknuté", "unlocked": "odomknuté", "locking": "zamyká sa", "unlocking": "odomyká sa",
         "jammed": "zaseknuté", "open": "otvorené", "opening": "otvára sa", "closed": "zatvorené", "closing": "zatvára sa",
         "off": "vypnuté", "disarmed": "nestráži", "armed_home": "stráži, keď ste doma", "armed_away": "stráži, keď ste preč",
         "armed_night": "stráži v noci", "arming": "začína strážiť", "pending": "čaká na kód", "triggered": "hlási poplach",
         "unavailable": "neodpovedá", "unknown": "neodpovedá"}

MENO_PLYNU = re.compile(r"\bplyn|\bgas\b")
MENO_VODY = re.compile(r"\bvod|\bwater\b")
VYPLN = {"prosim", "nam", "mne", "pre", "pri", "este", "teraz", "hned", "vsetko", "the"}
# Ako ľudia volajú zariadenie, ktoré má v Home Assistante iné meno.
INAK = {"lock": ("dver", "zam", "vchod", "dom", "byt"), "alarm_control_panel": ("alarm", "straz", "zabezpec", "dom"),
        "garage": ("garaz", "bran", "vrat", "dver"), "gate": ("bran", "vrat"), "door": ("dver", "bran", "vrat"),
        "cover": ("bran", "vrat"),
        "plyn": ("plyn", "hlavn", "ventil", "uzaver", "privod"), "valve": ("vod", "hlavn", "ventil", "uzaver", "privod"),
        "water_heater": ("vod", "bojler", "ohrev", "ohriev"), "climate": ("ohrev",), "switch": ("ohrev",)}


class Odmietnutie(Exception):
    """Žiadosť sa neprijme alebo nevykoná; text je odpoveď pre človeka."""


class Nenajdene(Odmietnutie):
    """Také zariadenie domácnosť nemá. Vetu dostane AI, možno človek hovoril o niečom inom."""


# --- nastavenie z profilu ------------------------------------------------------------------------------

@dataclass(frozen=True)
class Osoba:
    id: str
    meno: str
    entita: str
    vlastnik: bool
    host: bool | None = None               # staršie nastavenie nerozlišovalo hosťa od člena
    kalendar: str | None = None


@dataclass(frozen=True)
class Nastavenie:
    povolene: frozenset = frozenset()
    brany_s_ochranou: frozenset = frozenset()
    osoby: tuple = ()
    tlacidla: tuple = ()
    zle_tlacidla: tuple = ()                                # iný druh entity, fyzické tlačidlo to byť nemôže
    miestnosti: dict = field(default_factory=dict)          # oblasť v HA → {"id", "nazov", "hovori", "satelit"}
    zavlaha: frozenset = frozenset()                        # okruhy závlahy, púšťa ich len jej modul
    ludia: tuple = ()                                       # všetci z profilu, na prepojenie členov s účtom


def urcene_zariadenia(dane) -> dict:
    """Čo o zariadeniach povedal vlastník. Číta aj z nastavenia, ktoré inak neplatí: nejasný druh je radšej citlivý."""
    zariadenia = dane.get("zariadenia") if isinstance(dane, dict) else None
    if not isinstance(zariadenia, dict):
        return {}
    return {eid: druh if druh in (*DRUHY, BEZNE) else NEISTE for eid, druh in zariadenia.items() if isinstance(eid, str)}


def nacitaj_nastavenie(dane) -> Nastavenie:
    """Prísne: nejasné nastavenie nesmie nič povoliť, preto je každá odchýlka chyba."""
    # Zoznam „skripty“ číta povolene_skripty(), chyba v ňom nesmie vyradiť žiadosti.
    polia = {"povolene", "brany_s_ochranou", "osoby", "ludia", "tlacidla", "miestnosti", "zariadenia", "skripty", "zavlaha"}
    if not isinstance(dane, dict) or set(dane) - polia:
        raise ValueError("nastavenie má iné polia, než poznám")
    zoznamy = {k: dane.get(k) or [] for k in ("povolene", "brany_s_ochranou", "tlacidla", "zavlaha")}
    if any(not isinstance(z, list) or not all(isinstance(x, str) for x in z) for z in zoznamy.values()):
        raise ValueError("povolene, brany_s_ochranou, tlacidla a zavlaha majú byť zoznamy textov")
    if set(zoznamy["povolene"]) - set(DRUHY):
        raise ValueError("neznámy druh v poli povolene")
    urcene = urcene_zariadenia(dane)
    if NEISTE in urcene.values() or len(urcene) != len(dane.get("zariadenia") or {}):
        raise ValueError("neznámy druh v poli zariadenia")
    fyzicke = tuple(t for t in zoznamy["tlacidla"] if t.startswith(("event.", "binary_sensor.")))
    osoby, ludia = (tuple(Osoba(o["id"], o["meno"], o["entita"], o["vlastnik"] is True, o.get("host"), o.get("kalendar"))
                          for o in dane.get(kto) or []) for kto in ("osoby", "ludia"))
    miestnosti = {oblast: {"id": m["id"], "nazov": m["nazov"], "hovori": m["hovori"] is True, "satelit": m.get("satelit")}
                  for oblast, m in (dane.get("miestnosti") or {}).items()}
    return Nastavenie(frozenset(zoznamy["povolene"]), frozenset(zoznamy["brany_s_ochranou"]), osoby,
                      fyzicke, tuple(t for t in zoznamy["tlacidla"] if t not in fyzicke), miestnosti,
                      frozenset(zoznamy["zavlaha"]), ludia)


# --- čo a ako -------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Ciel:
    """Presne to, čo človek potvrdzuje. Pred vykonaním sa zostaví znova a musí byť rovnaké."""
    akcia: str
    entita: str
    register: str | None
    meno: str
    oblast: str
    sluzba: str
    druhy: frozenset
    udaje: tuple = ()                           # polia skriptu, dvojice meno a hodnota

    @property
    def text(self) -> str:
        return f"{AKCIE[self.akcia]}: {self.meno}" + (f" ({self.oblast})" if self.oblast else "")


def podari_sa(sluzba: str, stav: str) -> bool:
    """Je zariadenie v stave, o ktorý povel žiadal?"""
    if sluzba.startswith("alarm_control_panel.alarm_arm"):
        return stav.startswith("armed_") or stav == "arming"
    if sluzba.endswith(".turn_on"):
        return stav != "off" and stav not in NEZNAME
    return stav in HOTOVO.get(sluzba, {"off"})


def veta_o_stave(meno: str, stav: str) -> str:
    return f"{meno}: {STAVY.get(stav, 'zapnuté')}."


def _mena(dom: Dom, eid: str) -> list:
    return [dom.meno(eid), *(a for a in dom.podrobnosti.get(eid, {}).get("aliases") or [] if a)]


def _su_v_mene(vzor, dom: Dom, eid: str) -> bool:
    return bool(vzor.search(_norm(" | ".join([*_mena(dom, eid), eid.partition(".")[2]]))))


def _trieda(dom: Dom, eid: str) -> str | None:
    p = dom.podrobnosti.get(eid, {})
    return p.get("device_class") or dom.atributy.get(eid, {}).get("device_class") or p.get("original_device_class")


def druhy_zariadenia(dom: Dom, eid: str) -> frozenset:
    """Druhy zariadenia podľa toho istého triedenia, aké používa strážca aj stroj mozog."""
    return frozenset(dom.druhy.get(eid, {}))


def _plyn(dom: Dom, eid: str) -> bool:
    return _trieda(dom, eid) == "gas" or _su_v_mene(MENO_PLYNU, dom, eid)


def _priame(dom: Dom, eid: str, akcia: str) -> bool:
    domena = eid.partition(".")[0]
    if eid in dom.spustace:                                 # samo nič neotvára, len spúšťa automatizáciu
        return False
    return domena in DOMENY_AKCIE[akcia] and (domena != "switch" or "ohrev" in druhy_zariadenia(dom, eid))


def _sluzba(akcia: str, eid: str, atributy, dom: Dom) -> str:
    """Služba, ktorá žiadosť splní. Čo nie je jasné, ostáva na človeku."""
    domena, vie = eid.partition(".")[0], int(atributy.get("supported_features") or 0)
    if domena == "alarm_control_panel":
        rezim = next((r for bit, r in ((2, "away"), (1, "home"), (4, "night")) if vie & bit), None)
        if akcia == "zapni_alarm" and rezim is None:
            raise Odmietnutie(RUCNE)
        return f"alarm_control_panel.alarm_{'disarm' if akcia == 'vypni_alarm' else 'arm_' + rezim}"
    if domena == "lock":
        return "lock.lock" if akcia == "zamkni" else "lock.open" if akcia == "otvor" and vie & 1 else "lock.unlock"
    if domena in ("cover", "valve"):
        sluzba = f"{domena}.{'open' if akcia == 'otvor' else 'close'}_{domena}"
    else:
        sluzba = f"{domena}.turn_{'on' if akcia == 'zapni_ohrev' else 'off'}"
    voda = _trieda(dom, eid) == "water" or _trieda(dom, eid) is None and _su_v_mene(MENO_VODY, dom, eid)
    if not vie & VLASTNOST.get(sluzba, 0) and sluzba in VLASTNOST or sluzba == "valve.open_valve" and not voda:
        raise Odmietnutie(RUCNE)
    return sluzba


def _pyta_kod(akcia: str, atributy) -> bool:
    """Kód si nepamätáme ani vtedy, keď ho má uložený Home Assistant."""
    return bool(atributy.get("code_format")) and (akcia != "zapni_alarm" or atributy.get("code_arm_required", True))


def posud(akcia: str, eid: str, dom: Dom, stav, nastavenie: Nastavenie) -> Ciel:
    """Smie sa to s týmto zariadením a ako? Volá sa pri žiadosti aj tesne pred vykonaním."""
    druhy = druhy_zariadenia(dom, eid)
    if akcia == "otvor" and eid.startswith("valve.") and _plyn(dom, eid):
        raise Odmietnutie(PLYN)
    if not druhy & DRUH_AKCIE[akcia] or druhy - nastavenie.povolene - {NEISTE}:
        raise Odmietnutie(NEPOVOLENE)
    if akcia == "otvor" and eid in nastavenie.zavlaha:
        raise Odmietnutie(ZAVLAHA)
    if akcia == "zatvor" and eid.startswith("cover.") and eid not in nastavenie.brany_s_ochranou:
        raise Odmietnutie("Túto bránu na diaľku nezatváram, nemám potvrdené, že sa pred prekážkou zastaví. "
                          "Zatvorte ju, keď ju vidíte.")
    # Zariadenie, ktoré má v mene či na sebe ešte iný druh, môže robiť viac, než by človek čakal.
    if not _priame(dom, eid, akcia) or druhy - DRUH_AKCIE[akcia]:
        raise Odmietnutie(RUCNE)
    if stav is None or stav.state in NEZNAME:
        raise Odmietnutie(NEISTY_STAV)
    sluzba, meno = _sluzba(akcia, eid, stav.attributes, dom), dom.meno(eid)
    if podari_sa(sluzba, stav.state):
        raise Odmietnutie(veta_o_stave(meno, stav.state))
    if _pyta_kod(akcia, stav.attributes):
        raise Odmietnutie(KOD)
    return Ciel(akcia, eid, dom.entity.get(eid, {}).get("id"), meno, " ".join(_oblast(dom, eid)), sluzba, druhy)


# --- ktoré zariadenie človek myslel ----------------------------------------------------------------------

def _slova(text) -> list:
    return [s for s in re.findall(r"[a-z0-9]+", _norm(text)) if (len(s) > 2 or s.isdigit()) and s not in VYPLN]


def _zhoda(a: str, b: str) -> int | None:
    """Koľko písmen sa pri skloňovaní zmenilo; None, keď to nie je to isté slovo."""
    spolu = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    kratsie = min(len(a), len(b))
    if a == b:
        return 0
    return len(a) + len(b) - 2 * spolu if not a.isdigit() and spolu >= max(3, kratsie - 1) else None


def _skore(slova: list, meno: list, oblast: list, inak: tuple) -> tuple[bool, bool, int] | None:
    """(zaznelo celé meno, zaznelo niečo z mena, rozdiel v koncovkách), alebo None, keď niektoré slovo k zariadeniu nepatrí."""
    rozdiel, pouzite, cele = 0, set(), True
    for slovo in slova:
        zhody = [(z, i) for i, m in enumerate(meno) if (z := _zhoda(slovo, m)) is not None]
        if zhody:
            rozdiel += min(zhody)[0]
            pouzite.add(min(zhody)[1])
        elif any(_zhoda(slovo, o) is not None for o in oblast) or slovo.startswith(inak):
            cele = False
        else:
            return None
    return cele and len(pouzite) == len(meno), bool(pouzite), rozdiel


def _vyber(slovo: str, kandidati: list, dom: Dom) -> list:
    """Zariadenia, ktoré vete vyhovujú. Celé vyslovené meno vyhráva, potom časť mena, nakoniec len druh zariadenia."""
    slova, cele, ciastocne, len_druh = _slova(slovo), {}, [], []
    if not slova:
        return kandidati
    for eid in kandidati:
        domena, trieda = eid.partition(".")[0], _trieda(dom, eid)
        inak = INAK.get("plyn" if domena == "valve" and _plyn(dom, eid) else trieda if domena == "cover" else domena,
                        INAK.get(domena, ()))
        oblast = [s for o in _oblast(dom, eid) for s in _slova(o)]
        skore = [s for m in _mena(dom, eid) if (s := _skore(slova, _slova(m), oblast, inak))]
        if skore:
            (ciastocne if any(cast for _, cast, _ in skore) else len_druh).append(eid)
        if uplne := [rozdiel for je_cele, _, rozdiel in skore if je_cele]:
            cele[eid] = min(uplne)
    return [eid for eid, r in cele.items() if r == min(cele.values())] or ciastocne or len_druh


def _oblast(dom: Dom, eid: str) -> list:
    if eid not in dom.entity:
        return []
    return [o["name"] for a in dom._miesta(eid)["area_id"] if (o := dom.oblasti.get(a)) and o.get("name")]


def najdi(akcia: str, slovo: str, dom: Dom, stavy, nastavenie: Nastavenie) -> Ciel:
    """Jedno zariadenie podľa toho, čo človek povedal. Pri pochybnosti sa radšej opýta."""
    patria = sorted(eid for eid in dom.atributy if dom.bezna(eid) and druhy_zariadenia(dom, eid) & DRUH_AKCIE[akcia])
    priame = [e for e in patria if _priame(dom, e, akcia)]
    # „Zatvor vodu“ patrí uzáveru domu. Okruh závlahy sa hľadá, až keď slovu nič iné nevyhovie.
    najdene = (_vyber(slovo, [e for e in priame if e not in nastavenie.zavlaha], dom) or _vyber(slovo, priame, dom)
               or _vyber(slovo, [e for e in patria if e.partition(".")[0] in NEPRIAME], dom))
    if not najdene:
        raise Nenajdene("Také zariadenie som nenašla.")
    ciele, dovody = [], []
    for eid in najdene:
        try:
            ciele.append(posud(akcia, eid, dom, stavy(eid), nastavenie))
        except Odmietnutie as e:
            dovody.append(str(e))
    if not ciele:
        raise Odmietnutie(" ".join(dict.fromkeys(dovody)))
    if len(najdene) == 1:
        return ciele[0]
    mena = [dom.meno(eid) for eid in najdene]
    raise Odmietnutie(f"Nájdem ich viac: {', '.join(mena[:4])}. Povedzte to ešte raz aj s menom.")


def polievanie(co: str, udaje: dict) -> Ciel:
    """Cieľ žiadosti o polievanie; co je opis od modulu závlaha."""
    skript = "script." + ZAVLAHA_PUSTI
    return Ciel(POLEJ, skript, None, co, "", skript, frozenset({"ventily"}), tuple(udaje.items()))


# --- čakajúce žiadosti ------------------------------------------------------------------------------------

@dataclass(eq=False)
class Ziadost:
    ciel: Ciel
    odkial: str                                 # „Obývačka“ alebo „aplikácia“
    miestnost: str | None                       # kde povedať výsledok
    do: float
    znacka_oznamu: str                          # nie je tajná, len ňou telefón zmaže staré upozornenie
    znacky: dict = field(default_factory=dict, repr=False)          # tajná značka → (id osoby, user_id, potvrdiť)
    telefony: list = field(default_factory=list, repr=False)
    ohlasene: set = field(default_factory=set)  # tlačidlá, pri ktorých už zaznelo, čo sa má stať
    zaznam: dict = field(default_factory=dict)


class Ziadosti:
    """Čakajúce žiadosti sú len v pamäti: reštart ich zruší a po ňom sa nedá potvrdiť nič staré."""

    def __init__(self, cas, nahoda, platnost: float = PLATNOST, najviac: int = NAJVIAC_ZA_OKNO):
        self._cas, self._nahoda, self.platnost, self._najviac = cas, nahoda, platnost, najviac
        self._cakaju: list[Ziadost] = []
        self._prijate: list[float] = []

    def cakajuce(self) -> list:
        return [z for z in self._cakaju if self._cas() < z.do]

    def prijmi(self, ciel: Ciel, odkial: str, miestnost: str | None) -> Ziadost:
        teraz, cakaju = self._cas(), self.cakajuce()
        self._prijate = [t for t in self._prijate if teraz - t < OKNO]
        if any(z.ciel.entita == ciel.entita for z in cakaju):
            raise Odmietnutie("O toto už žiadosť čaká, potvrďte ju alebo počkajte minútu.")
        if len(cakaju) >= NAJVIAC_CAKA:
            raise Odmietnutie("Čakajú už tri žiadosti. Najprv ich potvrďte alebo zamietnite.")
        if len(self._prijate) >= self._najviac:
            pocet = "päť" if self._najviac == NAJVIAC_ZA_OKNO else self._najviac
            raise Odmietnutie(f"Za posledných desať minút prišlo {pocet} žiadostí. Skúste to o chvíľu alebo to urobte ručne.")
        z = Ziadost(ciel, odkial, miestnost, teraz + self.platnost, "redimo_domov_" + self._nahoda(8))
        self._cakaju.append(z)
        self._prijate.append(teraz)
        return z

    def pridaj_osobu(self, z: Ziadost, osoba: str, pouzivatel: str) -> dict:
        """Dve tajné značky pre jednu osobu: {True: potvrdiť, False: zamietnuť}."""
        nove = {ano: PREDPONA + self._nahoda(16) for ano in (True, False)}
        z.znacky.update({znacka: (osoba, pouzivatel, ano) for ano, znacka in nove.items()})
        return nove

    def podla_znacky(self, znacka: str, pouzivatel: str | None) -> tuple[Ziadost, str, bool] | None:
        """Platná žiadosť, osoba a jej odpoveď. Cudzí používateľ žiadosť ani nepotvrdí, ani nezruší."""
        for z in self.cakajuce():
            osoba, jej_pouzivatel, ano = z.znacky.get(znacka, (None, None, None))
            if osoba and pouzivatel and pouzivatel == jej_pouzivatel:
                return z, osoba, ano
        return None

    def ukonci(self, z: Ziadost) -> bool:
        """Rozhodne platnú žiadosť. True dostane len prvý, preto sa nedá použiť dvakrát. Vypršanú uzavrie časovač."""
        return self._cas() < z.do and self.odober(z)

    def caka(self, z: Ziadost) -> bool:
        return z in self._cakaju

    def odober(self, z: Ziadost) -> bool:
        """False znamená, že o žiadosti už niekto rozhodol."""
        if z not in self._cakaju:
            return False
        self._cakaju = [x for x in self._cakaju if x is not z]
        z.znacky.clear()
        return True


def nacitaj_zaznamy(ulozene) -> list:
    """Záznamy po štarte. Čo čakalo na človeka, reštart zrušil; ako dopadlo rozrobené, sa už nedozvieme."""
    koniec = {CAKA: "zrušená reštartom", VYKONAVA: "výsledok neviem, prerušil to reštart"}
    zoznam = ulozene.get("ziadosti", []) if isinstance(ulozene, dict) else []
    return [{**z, "vysledok": koniec.get(z.get("vysledok"), z.get("vysledok"))} for z in zoznam]
