"""Redimo Domov v Home Assistante: strážca citlivých zariadení a žiadosti, ktoré potvrdzuje človek.

Strážca sa nasadí prvý a nič, čo sa pokazí po ňom, ho nezastaví. Keď sa nedá nasadiť, integrácia stiahne citlivé
zariadenia z ponuky cez verejné volania a povie to v Opravách. Nastavenie vzniká z profilu domácnosti v balíku
packages/redimo_domov_straz.yaml, na obrazovke sa nemení. Zoznam skriptov, ktoré smie spúšťať AI, je v balíku
packages/redimo_domov_straz_skripty.yaml a po zmene modulov sa načíta bez reštartu.
"""
from __future__ import annotations

import logging

import probatio
from homeassistant.components import websocket_api
from homeassistant.core import callback
from homeassistant.helpers.issue_registry import IssueSeverity, async_create_issue, async_delete_issue
from homeassistant.helpers.reload import async_integration_yaml_config
from homeassistant.helpers.start import async_at_started

from .triedenie import ASISTENTI, BEZNE, DOMENY, PODLA_NAZVU, povolene_skripty
from .ziadosti import Nastavenie, nacitaj_nastavenie, urcene_zariadenia

_LOGGER = logging.getLogger(__name__)
DOMAIN = "redimo_domov"
HLAS = ["tts"]

# Každá časť sa načíta zvlášť: zmena v Home Assistante smie vyradiť jednu, nie všetky.
try:
    from . import straz
except Exception:
    _LOGGER.exception("Strážcu sa nepodarilo načítať")
    straz = None
try:
    from . import vybavenie
except Exception:
    _LOGGER.exception("Žiadosti sa nepodarilo načítať")
    vybavenie = None
try:
    from . import pravda
except Exception:
    _LOGGER.exception("Overovanie výsledku povelov sa nepodarilo načítať")
    pravda = None
try:
    from . import vetva
except Exception:
    _LOGGER.exception("Povely z vetvy sa nepodarilo načítať, vetva nič neovládne")
    vetva = None
try:
    from . import clenovia
except Exception:
    _LOGGER.exception("Členov domácnosti sa nepodarilo načítať")
    clenovia = None
try:
    from . import aplikacia
except Exception:
    _LOGGER.exception("Povely z aplikácie sa nepodarilo načítať, telefón a tablet dom neovládnu")
    aplikacia = None
try:
    from . import sluzby
except Exception:
    _LOGGER.exception("Pripojené služby sa nepodarilo načítať, dom funguje bez nich")
    sluzby = None
try:
    from . import nove
except Exception:
    _LOGGER.exception("Ponuku nových zariadení sa nepodarilo načítať, ponúkne ich stroj mozog")
    nove = None
try:
    from . import meno
except Exception:
    _LOGGER.exception("Zmenu mena asistentky sa nepodarilo načítať, meno ostáva, aké je v profile")
    meno = None
try:
    from . import dnes
except Exception:
    _LOGGER.exception("Súhrn dňa sa nepodarilo načítať, rozhovor o dnešku nič nevie")
    dnes = None
try:
    from . import pocuvanie
except Exception:
    _LOGGER.exception("Zákaz pokračovania rozhovoru sa nepodarilo načítať, jednotka môže počúvať bez oslovenia")
    pocuvanie = None
try:
    from . import tts as hlas_domu
except Exception:
    _LOGGER.exception("Prirodzený hlas sa nepodarilo načítať, dom hovorí miestnym")
    hlas_domu = None
try:
    from . import dennik
except Exception:
    _LOGGER.exception("Denník domu sa nepodarilo načítať, dom nepovie, čo urobil sám")
    dennik = None
try:
    from . import neskor
except Exception:
    _LOGGER.exception("Povely na neskôr sa nepodarilo načítať, AI ich odložiť nevie")
    neskor = None
try:
    from . import pritomnost
except Exception:
    _LOGGER.exception("Prítomnosť podľa domácej siete sa nepodarilo načítať, kto je doma, sa zisťuje ako doteraz")
    pritomnost = None


class Domov:
    def __init__(self, hass, zamery: dict, urcene: dict, povolene: dict):
        self.hass, self._zamery = hass, zamery              # intent_script tak, ako platil pri štarte
        self._urcene = urcene                               # čo o zariadeniach povedal vlastník v profile
        self._povolene = povolene                           # skripty zapnutých modulov pre AI s odtlačkom obsahu
        self.strazca = self.vybavenie = self.pravda = self.clenovia = self.aplikacia = self.sluzby = self.nove = None
        self.dnes = self.hlas = self.meno = self.neskor = self.pritomnost = None
        self.nastavenie_plati, self.pocuvanie_plati = True, False

    # --- výsledok povelu ----------------------------------------------------------------------------------

    def nasad_pravdu(self) -> None:
        """Pri štarte a znova po ňom, keď už svoje zámery zapísali aj svetlá a kúrenie."""
        try:
            if self.pravda is None:
                self.pravda = pravda.Pravda(self.hass)
                self.pravda.spusti()
            else:
                self.pravda.nasad()
        except Exception:
            _LOGGER.exception("Overovanie výsledku povelov sa nepodarilo nasadiť")

    # --- strážca ----------------------------------------------------------------------------------------

    def nasad_strazcu(self) -> None:
        try:
            self.strazca = straz.Strazca(self.hass, self._urcene, self._povolene)
            self.strazca.nasad()
        except Exception:
            _LOGGER.exception("Strážcu sa nepodarilo nasadiť")

    def pusti_vetvu(self) -> None:
        """Bez tejto služby automatizácie z vetvy neovládnu nič."""
        try:
            vetva.zaregistruj(self.hass, DOMAIN, self._straz_plati)
        except Exception:
            _LOGGER.exception("Povely z vetvy sa nepodarilo spustiť, vetva nič neovládne")

    async def nacitaj_skripty(self) -> None:
        """Moduly sa zmenili. Keď sa zoznam nedá prečítať, AI nedostane žiadny skript, ktorý sa nedá posúdiť."""
        self._povolene = povolene_skripty((await async_integration_yaml_config(self.hass, DOMAIN) or {}).get(DOMAIN))
        self.strazca.povol(self._povolene)

    def _straz_plati(self) -> bool:
        try:
            return self.strazca.plati()
        except Exception:
            return False

    def skontroluj_straz(self) -> bool:
        """Platí obal? Keď nie, druhá cesta stiahne citlivé zariadenia z ponuky a človek sa to dozvie."""
        plati = self._straz_plati()
        self._oprava("straz", not plati)
        if not plati:
            self._stiahni_citlive()
        return plati

    def _stiahni_citlive(self) -> None:
        try:
            from homeassistant.components.homeassistant.const import DATA_EXPOSED_ENTITIES
            from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
        except ImportError:
            _LOGGER.error("Ponuku pre hlas sa nedá zmeniť, citlivé zariadenia stiahne stroj mozog")
            return
        for asistent in ASISTENTI:
            self._skus(self.hass.data[DATA_EXPOSED_ENTITIES].async_set_expose_new_entities, asistent, False)
            for eid in self._citlive():
                self._skus(async_expose_entity, self.hass, asistent, eid, False)

    def _citlive(self) -> list:
        try:
            return [eid for eid, druhy in straz.zostav_dom(self.hass, None, self._urcene, self._povolene).druhy.items() if druhy]
        except Exception:                                   # bez triedenia radšej všetko, čo citlivé byť môže
            domeny = {*DOMENY, *PODLA_NAZVU, "climate"}
            return [s.entity_id for s in self.hass.states.async_all()
                    if s.entity_id.partition(".")[0] in domeny or self._urcene.get(s.entity_id, BEZNE) != BEZNE]

    def _skus(self, volanie, *argumenty) -> None:
        try:
            volanie(*argumenty)
        except Exception as e:
            _LOGGER.error("Zariadenie sa nepodarilo stiahnuť z ponuky pre hlas (%s)", type(e).__name__)

    # --- čo si domácnosť napísala sama ---------------------------------------------------------------------

    async def obchadzky(self) -> list | None:
        """Mená vlastných viet, ktoré obchádzajú potvrdenie. None, keď sa to nedá zistiť."""
        try:
            zamery = (await async_integration_yaml_config(self.hass, "intent_script") or {}).get("intent_script")
        except Exception:
            zamery = None
        try:
            najdene = straz.najdi_obchadzky(self.hass, self.strazca.dom(), self._zamery if zamery is None else zamery)
        except Exception:
            _LOGGER.exception("Vlastné automatizácie sa nepodarilo skontrolovať")
            return None
        mena = sorted(set(najdene.values()))
        self._oprava("obchadzka", bool(mena), mena=", ".join(mena))
        return mena

    async def skontroluj(self, *_) -> None:
        self.skontroluj_straz()
        self.nasad_pravdu()
        self.zle_tlacidla()
        await self.obchadzky()
        if self.clenovia is not None:
            await self.clenovia.uplatni()

    def zle_tlacidla(self) -> list:
        """Mená tlačidiel na potvrdenie, ktoré nie sú fyzické. Rodina by sa na ne márne spoliehala."""
        try:
            mena = self.vybavenie.zle_tlacidla() if self.vybavenie else []
        except Exception:
            _LOGGER.exception("Tlačidlá na potvrdenie sa nepodarilo skontrolovať")
            return []
        self._oprava("tlacidlo", bool(mena), mena=", ".join(mena))
        return mena

    def _spustace(self, iste: bool) -> list:
        """Mená zariadení, ktoré hlas nedostane, lebo spúšťajú (alebo možno spúšťajú) otváranie. Pri vlastných prepínačoch
        modulov, do ktorých nevidno, niet pre človeka čo riešiť, preto sa nevymenúvajú. Hlas ich nedostane tiež."""
        try:
            dom = self.strazca.dom()
        except Exception:                                   # že strážca dom nepozná, hovorí už „straz“
            return []
        return sorted({dom.meno(eid) for eid, otvara in dom.spustace.items() if otvara is iste
                       and (iste or not eid.startswith(f"input_boolean.{DOMAIN}_"))})

    def _oprava(self, co: str, treba: bool, **udaje) -> None:
        if treba:
            async_create_issue(self.hass, DOMAIN, co, is_fixable=False, severity=IssueSeverity.ERROR, translation_key=co,
                               translation_placeholders=udaje or None)
        else:
            async_delete_issue(self.hass, DOMAIN, co)

    # --- žiadosti -------------------------------------------------------------------------------------------

    async def spusti_ziadosti(self, dane) -> None:
        """Zlé nastavenie nič nepovolí: vety ostanú, odpoveďou je, že to vlastník nepovolil."""
        try:
            nastavenie = nacitaj_nastavenie(dane)
        except Exception:
            _LOGGER.exception("Nastavenie strážcu sa nedá použiť")
            nastavenie, self.nastavenie_plati = Nastavenie(), False
        try:
            self.vybavenie = vybavenie.Vybavenie(self.hass, lambda: self.strazca.dom(), nastavenie, self._podpisani)
            await self.vybavenie.spusti()
        except Exception:
            _LOGGER.exception("Žiadosti sa nepodarilo spustiť")
            self.vybavenie = None
        self._oprava("ziadosti", self.vybavenie is None or not self.nastavenie_plati)
        await self._spusti_clenov(nastavenie)

    def _podpisani(self):
        """Členovia, len keď má domácnosť podpísané členstvo. Dovtedy o potvrdení rozhoduje profil."""
        return self.clenovia if self.clenovia is not None and self.clenovia.plati() else None

    async def _spusti_clenov(self, nastavenie) -> None:
        try:
            self.clenovia = clenovia.Clenovia(self.hass, lambda: self.vybavenie, lambda: self.strazca.dom(), nastavenie)
            await self.clenovia.spusti()
            for prikaz in clenovia.PRIKAZY:
                websocket_api.async_register_command(self.hass, prikaz)
            if self.strazca is not None:
                self.strazca.ziadatel, self.strazca.smie_ziadatel = clenovia.ZIADATEL, self.clenovia.smie_ziadatel
        except Exception:                                   # účty ostanú s oprávneniami, ktoré majú uložené
            _LOGGER.exception("Členov domácnosti sa nepodarilo spustiť")

    async def spusti_pritomnost(self) -> None:
        """Bez tejto časti sa o tom, kto je doma, rozhoduje ako doteraz, bez domácej siete. Ide po členoch: stav nesie ich mená."""
        try:
            p = pritomnost.Pritomnost(self.hass, lambda: self.clenovia)
            await p.spusti()
            for prikaz in pritomnost.PRIKAZY:
                websocket_api.async_register_command(self.hass, prikaz)
            self.pritomnost = p
        except Exception:
            _LOGGER.exception("Prítomnosť podľa domácej siete sa nepodarilo spustiť")

    def spusti_aplikaciu(self) -> None:
        """Bez týchto príkazov aplikácia v telefóne povie, že sa s domom nevie spojiť. Hlas ide ďalej."""
        try:
            self.aplikacia = aplikacia.Aplikacia(self.hass, self)
            for prikaz in (*aplikacia.PRIKAZY, *aplikacia.PRIKAZY_PRITOMNOSTI):
                websocket_api.async_register_command(self.hass, prikaz)
        except Exception:
            _LOGGER.exception("Povely z aplikácie sa nepodarilo spustiť")

    def spusti_sluzby(self) -> None:
        """Bez tejto časti sa pripojené služby neovládajú, dom funguje ďalej."""
        try:
            self.sluzby = sluzby.Sluzby(self.hass, self)
            self.sluzby.spusti()
            for prikaz in sluzby.PRIKAZY:
                websocket_api.async_register_command(self.hass, prikaz)
        except Exception:
            _LOGGER.exception("Pripojené služby sa nepodarilo spustiť")

    async def spusti_nove(self) -> None:
        """Bez tejto časti nové zariadenia ponúkne stroj mozog, len neskôr a bez otázky na miestnosť."""
        try:
            self.nove = nove.Nove(self.hass, self)
            await self.nove.spusti()
            for prikaz in nove.PRIKAZY:
                websocket_api.async_register_command(self.hass, prikaz)
            async_at_started(self.hass, self.nove.prezri)
        except Exception:
            _LOGGER.exception("Ponuku nových zariadení sa nepodarilo spustiť")
            self.nove = None

    async def spusti_meno(self) -> None:
        """Bez tejto časti sa meno mení len v profile domácnosti."""
        try:
            self.meno = meno.Meno(self.hass, self)
            await self.meno.spusti()
            for prikaz in meno.PRIKAZY:
                websocket_api.async_register_command(self.hass, prikaz)
        except Exception:
            _LOGGER.exception("Zmenu mena asistentky sa nepodarilo spustiť")
            self.meno = None

    async def spusti_neskor(self) -> None:
        if neskor is None or self.vybavenie is None or self.strazca is None:
            return
        try:
            self.neskor = neskor.Neskor(self.hass, self)
            await self.neskor.spusti()
        except Exception:
            _LOGGER.exception("Povely na neskôr sa nepodarilo spustiť")
            self.neskor = None

    # --- súhrn dňa pre rozhovor ------------------------------------------------------------------------------

    async def spusti_dnes(self) -> None:
        """Bez súhrnu rozhovor funguje ďalej, len o dnešku nič nevie. Bez strážcu niet kto povie, čo smie kto vidieť."""
        if self.strazca is None:
            return
        try:
            suhrn = dnes.Dnes(self.hass, self)
            await suhrn.spusti()
            websocket_api.async_register_command(self.hass, _ws_dnes)
            self.dnes = suhrn
        except Exception:
            _LOGGER.exception("Súhrn dňa sa nepodarilo spustiť, rozhovor o dnešku nič nevie")

    def nasad_pocuvanie(self) -> None:
        """Zabráni Home Assistantu pokračovať v počúvaní bez nového oslovenia."""
        self.pocuvanie_plati = False
        try:
            if pocuvanie is None:
                _LOGGER.error("Zákaz pokračovania rozhovoru nie je dostupný")
            else:
                self.pocuvanie_plati = pocuvanie.Pocuvanie(
                    self.hass, lambda: self.vybavenie.nastavenie.miestnosti if self.vybavenie else {}).nasad()
        except Exception:
            _LOGGER.exception("Zákaz pokračovania rozhovoru sa nepodarilo nasadiť")
            self.pocuvanie_plati = False
        self._oprava("pocuvanie", not self.pocuvanie_plati)

    async def spusti_hlas(self) -> None:
        """Bez tejto časti niet prirodzeného hlasu. Krok 08-hlas potom asistentke vráti miestny."""
        try:
            hlas = hlas_domu.Hlas(self.hass)
            await hlas.spusti()
            websocket_api.async_register_command(self.hass, _ws_hlas)
            self.hlas = hlas
        except Exception:
            _LOGGER.exception("Prirodzený hlas sa nepodarilo spustiť, dom hovorí miestnym")

    async def zaloz_hlas(self, zaznam) -> None:
        try:
            await self.hass.config_entries.async_forward_entry_setups(zaznam, HLAS)
        except Exception:
            _LOGGER.exception("Prirodzený hlas sa nepodarilo založiť")
            self.hlas = None

    def spusti_dennik(self) -> None:
        """Bez neho dom funguje ďalej, len na otázku, čo sám urobil, povie, že nevie."""
        try:
            dennik.Dennik(self.hass).spusti()
        except Exception:
            _LOGGER.exception("Denník domu sa nepodarilo spustiť")

    def suhrn_dna(self) -> str | None:
        """Chyba súhrnu nesmie AI vziať nástroje ani zastaviť odpoveď."""
        try:
            return self.dnes.suhrn() if self.dnes else None
        except Exception:
            _LOGGER.exception("Súhrn dňa sa nepodarilo zložiť")
            return None

    async def stav(self) -> dict:
        """Odpoveď pre kontrolu na stroji mozog."""
        plati = self.skontroluj_straz()
        v = self.vybavenie
        potvrdia, nepotvrdia = v.kto_potvrdi() if v else ([], [])
        vysledok = {"straz": plati, "ziadosti": v is not None and self.nastavenie_plati,
                    "obchadzky": await self.obchadzky(), "potvrdia": potvrdia, "nepotvrdia": nepotvrdia,
                    "tlacidlo": bool(v and v.tlacidla()), "zle_tlacidla": self.zle_tlacidla(),
                    "spustace": self._spustace(True), "spustace_neiste": self._spustace(False),
                    "clenovia": await self.clenovia.stav() if self.clenovia else None}
        if not self.pocuvanie_plati:                      # staršia úspešná odpoveď ostáva spätne zlučiteľná
            vysledok["pocuvanie"] = False
        return vysledok


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): "redimo_domov/odkazy", probatio.Required("osoba"): str})
@callback
def _ws_odkazy(hass, connection, msg):
    r = hass.data[DOMAIN].rozhovor
    connection.send_result(msg["id"], [{"text": x["text"], "do": x["do"]} for x in r.vyber(msg["osoba"])])


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): "redimo_domov/zelanie", probatio.Required("kluc"): str,
                                  probatio.Required("cislo"): int, probatio.Required("stav"): str})
@websocket_api.async_response
async def _ws_zelanie(hass, connection, msg):
    await hass.data[DOMAIN].rozhovor.vysledok(msg["kluc"], msg["cislo"], msg["stav"])
    connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): "redimo_domov/stav"})
@websocket_api.async_response
async def _ws_stav(hass, connection, msg) -> None:
    connection.send_result(msg["id"], await hass.data[DOMAIN].stav())


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): "redimo_domov/skripty"})
@websocket_api.async_response
async def _ws_skripty(hass, connection, msg) -> None:
    await hass.data[DOMAIN].nacitaj_skripty()
    connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): "redimo_domov/dnes",
                                  probatio.Optional("nastavenie"): probatio.Any(dict, None)})
@callback
def _ws_dnes(hass, connection, msg) -> None:
    """Z čoho sa skladá súhrn dňa. S poľom nastavenie ho stroj mozog zmení, None ho vypne."""
    _vymen_nastavenie(hass.data[DOMAIN].dnes, "súhrnu dňa", connection, msg)


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): "redimo_domov/hlas",
                                  probatio.Optional("nastavenie"): probatio.Any(dict, None)})
@callback
def _ws_hlas(hass, connection, msg) -> None:
    """Z ktorých prirodzených hlasov sa smie vyberať a kade idú. None ich vypne hneď."""
    _vymen_nastavenie(hass.data[DOMAIN].hlas, "prirodzeného hlasu", connection, msg)


def _vymen_nastavenie(cast, coho: str, connection, msg) -> None:
    try:
        if "nastavenie" in msg:
            cast.nastav(msg["nastavenie"])
        connection.send_result(msg["id"], cast.nastavenie)
    except (ValueError, KeyError, TypeError) as e:
        connection.send_error(msg["id"], "invalid_format", f"Nastavenie {coho} sa nedá použiť ({type(e).__name__}).")


async def async_setup_entry(hass, entry) -> bool:
    """Záznam integrácie nesie formuláre členov a domácej skupiny (config_flow.py) a entity pripojených služieb, všetko ostatné
    robí async_setup."""
    domov = hass.data.get(DOMAIN)
    if getattr(domov, "hlas", None) is not None:
        await domov.zaloz_hlas(entry)
    if getattr(domov, "sluzby", None) is not None:
        await domov.sluzby.zaloz_platformy(entry)
    return True


async def async_unload_entry(hass, entry) -> bool:
    domov = hass.data.get(DOMAIN)
    if getattr(domov, "hlas", None) is not None and not await hass.config_entries.async_unload_platforms(entry, HLAS):
        return False
    return getattr(domov, "sluzby", None) is None or await domov.sluzby.zrus_platformy(entry)


def _priprav_pamat(domov, config):
    """Iba existujúce nastavenie spojenia z balíka. Žiadny údaj o účte od volajúceho."""
    import ipaddress
    import re
    from homeassistant.core import SupportsResponse
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    def povodny(policko):
        # Overená konfigurácia rest_command používa Template. Nevykresľovať ju ani neporovnávať repr.
        text = getattr(policko, "template", policko)
        return text if isinstance(text, str) else ""

    zdroj = (config.get("rest_command") or {}).get("redimo_domov_pamat") or {}
    url = povodny(zdroj.get("url"))
    cesta = re.fullmatch(r"http://([0-9.]+):4010/\{\{ povel \}\}", url)
    hlavicka = povodny((zdroj.get("headers") or {}).get("Authorization"))
    payload = povodny(zdroj.get("payload"))
    suhlas = payload == "{{ dict(udaje, vyznam=true) | to_json }}"
    chyba = {"ok": False, "dovod": "pristup"}

    def clen(ucet):
        cl = domov.clenovia
        if not ucet or not cl or not cl.plati():
            return None
        platni = [c for c in cl.clenovia() if c["ucet"] == ucet and cl.je_platny(c)]
        return dict(platni[0]) if len(platni) == 1 else None

    async def vykonaj(povel, udaje, ucet):
        if not cesta or not hlavicka or not isinstance(povel, str) or povel not in {"uloz", "zmaz", "oprav", "moje", "hladaj", "suvisi", "zoznam", "dopln"}:
            return chyba
        cl = domov.clenovia
        c = clen(ucet)
        if ucet and not c:
            # Bez väzby len spoločné čítanie. Známy neplatný člen nesmie prejsť na hlasový režim.
            if povel not in ("hladaj", "suvisi", "zoznam") or (cl and cl.podla_uctu(ucet)):
                return chyba
        if not c and povel in ("oprav", "moje"):
            return chyba
        if c and c["uloha"] == "dieta" and povel in ("oprav", "zmaz"):
            return chyba
        spolocne = c and c["uloha"] not in ("dieta", "host") and cl.smie(c, "ovladat")
        povolene = False
        if suhlas and povel in ("hladaj", "suvisi", "dopln"):
            try:
                teraz = await async_integration_yaml_config(domov.hass, "rest_command") or {}
                nove = teraz["rest_command"]["redimo_domov_pamat"]
                povolene = (povodny(nove["payload"]) == payload and povodny(nove["url"]) == url
                            and povodny(nove["headers"]["Authorization"]) == hlavicka)
            except Exception:
                povolene = False
        if c and clen(ucet) != c:
            return chyba
        headers = {"Authorization": hlavicka, "X-Domov-Vyznam": "1" if povolene else "0"}
        if c:
            headers["X-Domov-Clen"] = c["osoba"]
            if spolocne and (povel != "moje" or udaje.get("spolocne") is True):
                headers["X-Domov-Spolocne"] = "1"
        telo = {k: v for k, v in udaje.items() if k in {"id", "co", "text"}}
        try:
            ip = ipaddress.IPv4Address(cesta[1])
            if not ip.is_private or ip.is_loopback or ip.is_link_local:
                return chyba
            session = async_get_clientsession(domov.hass)
            ciel = "clen-v1/" + povel if c else povel
            async with session.post(f"http://{ip}:4010/{ciel}", json=telo, headers=headers,
                                    timeout=8, allow_redirects=False) as odpoved:
                if odpoved.status == 200:
                    vysledok = await odpoved.json()
                    if c and clen(ucet) != c:
                        return chyba
                    return vysledok
        except Exception:
            pass  # bez textu žiadosti alebo hlavičiek
        return chyba

    async def sluzba(volanie):
        povel = volanie.data.get("povel")
        udaje = volanie.data.get("udaje") or {}
        if povel == "dopln" and volanie.context.user_id or not isinstance(udaje, dict):
            return {"content": chyba}
        # Do spoločného senzora smeruje iba náhodný odkaz. Skutočné čísla
        # prihláseného člena ostanú tu do ďalšej vety, najviac dve minúty.
        kto, veta = volanie.context.user_id, volanie.context.id
        c = clen(kto)
        if kto and not c and (povel not in ("hladaj", "suvisi", "zoznam") or udaje.get("na_zmazanie")):
            return {"content": chyba}
        kluc = (domov.clenovia.snimka["dom"], c["osoba"], kto) if c else None
        teraz = domov.hass.loop.time()
        for k, zaznam in list(caka.items()):
            if zaznam[0] <= teraz:
                del caka[k]
        cisla = udaje.get("id")
        if povel == "zmaz":
            if not isinstance(cisla, list) or not cisla:
                return {"content": chyba}
            if c:
                z = caka.get(kluc)
                if not z or not veta or z[1] == veta or cisla != [z[2]]:
                    return {"content": chyba}
                del caka[kluc]
                udaje = {"id": z[3]}
            elif any(type(i) is not int for i in cisla):
                return {"content": chyba}
        priprav = c and povel == "hladaj" and udaje.get("na_zmazanie") is True
        if priprav:
            caka.pop(kluc, None)
        d = await vykonaj(povel, udaje, kto)
        if priprav and d.get("ok"):
            if not veta or not d.get("presne") or not 1 <= d["pocet"] <= 3:
                return {"content": d}
            import secrets
            odkaz = "p-" + secrets.token_hex(16)
            caka[kluc] = (domov.hass.loop.time() + 120, veta, odkaz, [v["id"] for v in d["najdene"]])
            d["potvrdenie"] = [odkaz]
        if povel == "zmaz" and d.get("zmazane") != len(udaje["id"]):
            return {"content": chyba}
        return {"content": d}

    caka = {}
    domov.pamat = vykonaj
    domov.hass.services.async_register(DOMAIN, "pamat", sluzba, supports_response=SupportsResponse.OPTIONAL)


async def async_setup(hass, config) -> bool:
    domov = hass.data[DOMAIN] = Domov(hass, dict(config.get("intent_script") or {}), urcene_zariadenia(config.get(DOMAIN)),
                                      povolene_skripty(config.get(DOMAIN)))
    domov.nasad_pocuvanie()                               # nesmie ho zastaviť chyba žiadnej ďalšej časti štartu
    domov.nasad_strazcu()
    domov.skontroluj_straz()
    domov.pusti_vetvu()
    domov.nasad_pravdu()
    websocket_api.async_register_command(hass, _ws_stav)
    websocket_api.async_register_command(hass, _ws_skripty)
    await domov.spusti_ziadosti(config.get(DOMAIN) or {})
    await domov.spusti_pritomnost()
    _priprav_pamat(domov, config)
    try:
        from . import hlasenia
        await hlasenia.spusti(hass)
    except Exception:
        _LOGGER.exception("Odložené hlásenia sa nepodarilo pripraviť")
    try:
        from . import prosby
        await prosby.spusti(hass)
    except Exception:
        _LOGGER.exception("Úložisko prosieb sa nepodarilo pripraviť")
    try:
        from . import rozhovor
        await rozhovor.spusti(domov)
        websocket_api.async_register_command(hass, _ws_odkazy)
        websocket_api.async_register_command(hass, _ws_zelanie)
    except Exception:
        _LOGGER.exception("Miestne odpovede sa nepodarilo pripraviť")
    domov.spusti_sluzby()
    await domov.spusti_nove()
    await domov.spusti_meno()
    await domov.spusti_neskor()
    domov.spusti_aplikaciu()
    await domov.spusti_dnes()
    await domov.spusti_hlas()
    try:
        from .prehlady import Prehlady
        await Prehlady(hass, domov).spusti()
    except Exception:
        _LOGGER.exception("Pozastavenie svetiel a kontrolu spojenia sa nepodarilo spustiť")
    domov.spusti_dennik()
    try:
        from . import ucenie
        ucenie.priprav(hass, domov)
    except Exception:
        _LOGGER.exception("Formulár učenia sa nepodarilo pripraviť")
    async_at_started(hass, domov.skontroluj)                # až po štarte sú známe všetky zariadenia a automatizácie
    hass.bus.async_listen("automation_reloaded", domov.skontroluj)
    if not hass.config_entries.async_entries(DOMAIN):       # bez záznamu by integrácia nemala tlačidlo Nastaviť
        hass.async_create_task(hass.config_entries.flow.async_init(DOMAIN, context={"source": "import"}, data={}))
    return True
