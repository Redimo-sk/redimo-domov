"""Nové zariadenia: čo v Home Assistante pribudlo, to dom sám ponúkne a raz sa opýta, v ktorej je miestnosti.

Spúšťa to udalosť registra, nie hodiny; časovač na stroji mozog sa príkazom redimo_domov/nove pýta len pre istotu. Bežné
zariadenie hlas pozná hneď podľa mena, po odpovedi aj podľa miestnosti, a stroj mozog ho zaradí do modulov. Citlivé (zámok, brána,
alarm, uzáver, ohrev, kamera) dostane len miestnosť: či oň smie hlas požiadať, určí správca v profile domácnosti. Veľa zariadení
naraz je jedna otázka, na to isté sa dom nepýta druhýkrát a čo človek odmietne, to už neponúka.
"""
from __future__ import annotations

import asyncio
import logging
import secrets
from datetime import datetime
from functools import partial

import probatio
from homeassistant.components import persistent_notification, websocket_api
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.core import callback
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er, intent
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.issue_registry import IssueSeverity, async_create_issue, async_delete_issue
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import ziadosti as zi
from .triedenie import JADRO, SVETLO, _norm
from .vybavenie import MENO, UDALOST, Zamer, je_ticho

_LOGGER = logging.getLogger(__name__)
DOMENA = "redimo_domov"
OPRAVA = "nove_zariadenia"
PREDPONA = "REDIMO_NOVE_"                       # iná než pri žiadostiach, tie by jej tlačidlá brali za svoje
IZBA = "izba_"                                  # miestnosť sa môže volať aj Iná, tlačidlo ju nesmie zameniť
# Párovanie pridáva entity po jednej a človek popri ňom vyberá miestnosť. Otázka preto počká na chvíľu ticha, najviac toľkoto.
UTICHNE, NAJNESKOR, ZNOVA = 45, 150, 60
POKUSOV = 3                                     # koľkokrát ešte počká na entitu, ktorá nemá stav
SPOLU = 900                                     # čo pribudne do štvrť hodiny, pripojí sa k otázke, ktorá ešte čaká
VYMENUJ, POVEDZ = 4, 3                          # viac kusov sa už len spočíta; nahlas sa pýta len na niekoľko

# Druh a ako ho povedať: jeden, dva až štyri, päť a viac. Poradie hovorí, čo je na prístroji hlavné: zásuvka, ktorá meria aj
# spotrebu, je zásuvka. Čo tu nie je, to dom neovláda ani nečíta.
DRUHY = {
    "lock": ("zámok", "zámky", "zámkov"),
    "alarm_control_panel": ("alarm", "alarmy", "alarmov"),
    "cover.garage": ("garážová brána", "garážové brány", "garážových brán"),
    "cover.gate": ("brána", "brány", "brán"),
    "cover.door": ("dvere na motor", "dvere na motor", "dverí na motor"),
    "cover": ("roleta", "rolety", "roliet"),
    "camera": ("kamera", "kamery", "kamier"),
    "valve": ("uzáver", "uzávery", "uzáverov"),
    "water_heater": ("ohrievač vody", "ohrievače vody", "ohrievačov vody"),
    "siren": ("siréna", "sirény", "sirén"),
    "vacuum": ("vysávač", "vysávače", "vysávačov"),
    "lawn_mower": ("kosačka", "kosačky", "kosačiek"),
    "assist_satellite": ("hlasová jednotka", "hlasové jednotky", "hlasových jednotiek"),
    "media_player.tv": ("televízor", "televízory", "televízorov"),
    "media_player.speaker": ("reproduktor", "reproduktory", "reproduktorov"),
    "media_player": ("prehrávač", "prehrávače", "prehrávačov"),
    "climate": ("kúrenie alebo klimatizácia", "kúrenia a klimatizácie", "kúrení a klimatizácií"),
    "humidifier": ("zvlhčovač", "zvlhčovače", "zvlhčovačov"),
    "fan": ("ventilátor", "ventilátory", "ventilátorov"),
    "light": ("svetlo", "svetlá", "svetiel"),
    "switch.outlet": ("zásuvka", "zásuvky", "zásuviek"),
    "switch": ("vypínač", "vypínače", "vypínačov"),
    "remote": ("diaľkový ovládač", "diaľkové ovládače", "diaľkových ovládačov"),
    "event.button": ("tlačidlo", "tlačidlá", "tlačidiel"),
    "button": ("tlačidlo", "tlačidlá", "tlačidiel"),
    **{f"binary_sensor.{t}": ("snímač pohybu", "snímače pohybu", "snímačov pohybu") for t in ("motion", "occupancy", "presence")},
    **{f"binary_sensor.{t}": ("snímač otvorenia", "snímače otvorenia", "snímačov otvorenia")
       for t in ("door", "window", "opening", "garage_door")},
    "binary_sensor.moisture": ("snímač vody", "snímače vody", "snímačov vody"),
    "binary_sensor.smoke": ("snímač dymu", "snímače dymu", "snímačov dymu"),
    **{f"binary_sensor.{t}": ("snímač plynu", "snímače plynu", "snímačov plynu") for t in ("gas", "carbon_monoxide")},
    "sensor.temperature": ("teplomer", "teplomery", "teplomerov"),
    "sensor.humidity": ("vlhkomer", "vlhkomery", "vlhkomerov"),
    "sensor.illuminance": ("snímač svetla", "snímače svetla", "snímačov svetla"),
    **{f"sensor.{t}": ("snímač vzduchu", "snímače vzduchu", "snímačov vzduchu")
       for t in ("carbon_dioxide", "pm25", "pm10", "aqi", "volatile_organic_compounds")},
    **{f"sensor.{t}": ("merač spotreby", "merače spotreby", "meračov spotreby") for t in ("power", "energy", "water", "gas")},
}
PORADIE = {druh: i for i, druh in enumerate(DRUHY)}
DOMENY = {druh.partition(".")[0] for druh in DRUHY}
POHYB = {f"binary_sensor.{t}" for t in ("motion", "occupancy", "presence")}
# Čo je na vypínači, z ktorého mena to nevidno. S prvými dvoma ho dostane hlas, tretie ostáva na správcovi.
UCELY = {"svetlo": "Svetlo", "bezne": "Zásuvku alebo spotrebič", "ine": "Niečo iné"}

V_APLIKACII = "v aplikácii Home Assistant: Nastavenia, Systém, Opravy."
CITLIVE = "Hlas sám ovládať nebude: {}. O čo smie požiadať, určí správca v profile domácnosti."
VYBAVENE = "Toto je už vybavené."
NEPOZNAM = f"Miestnosť „{{}}“ nepoznám. Vyberte ju, prosím, {V_APLIKACII}"
NEZAPISANE = "Miestnosť sa mi nepodarilo zapísať. Vyberte ju, prosím, v Home Assistante na stránke zariadenia."
NIC_NOVE = "Žiadne nové zariadenie na miestnosť nečaká."
POPIS_NOVE = (
    "Zapíše, v ktorej miestnosti je nové zariadenie, ktoré v dome pribudlo a dom sa naň pýtal. Použi ho, keď človek povie, kam "
    "nové zariadenie dal, alebo že ho používať nechce. Zopakuj odpoveď nástroja.")
POPIS_IZBY = "Miestnosť, napríklad kuchyňa. Pomlčka, keď ho človek používať nechce."
POPIS_KTORE = "Druh alebo meno zariadenia, napríklad svetlo. Bez neho, keď je nové len jedno."


def druh_entity(dom, eid: str) -> str | None:
    domena = eid.partition(".")[0]
    return next((d for d in (f"{domena}.{dom._trieda(eid)}", domena) if d in DRUHY), None)


def _spoj(casti: list) -> str:
    return " a ".join(x for x in (", ".join(casti[:-1]), casti[-1]) if x)


def _pocet(n: int, druh: str) -> str:
    return f"{n} {DRUHY[druh][0 if n == 1 else 1 if n < 5 else 2]}"


def predstav(kusy: list) -> str:
    """„svetlo Lampa a zámok Vchod“, pri väčšom počte „5 svetiel a 3 zásuvky“."""
    if len(kusy) <= VYMENUJ:
        return _spoj([k["meno"] if _norm(DRUHY[k["druh"]][0]) in _norm(k["meno"]) else f"{DRUHY[k['druh']][0]} {k['meno']}"
                      for k in kusy])
    pocty: dict = {}
    for k in sorted(kusy, key=lambda k: PORADIE[k["druh"]]):
        prvy = next((d for d in pocty if DRUHY[d] == DRUHY[k["druh"]]), k["druh"])       # snímač pohybu má viac typov
        pocty[prvy] = pocty.get(prvy, 0) + 1
    return _spoj([_pocet(n, d) for d, n in pocty.items()])


class Nove:
    def __init__(self, hass, domov, nahoda=secrets.token_hex):
        self.hass, self._domov, self._nahoda = hass, domov, nahoda
        self._sklad, self._zamok = Store(hass, 1, DOMENA + "_nove"), asyncio.Lock()
        self.videne: set | None = None                  # čísla entít a zariadení, ktoré dom už pozná; None pred prvým behom
        self.vybavene, self.odmietnute = set(), set()   # o čo sa postaral tento program, a čo človek nechcel
        self.caka, self.otazky, self.zaradit = {}, {}, {}
        self._prve, self._poradie, self._pokusy = None, 0, 0
        self.zamer = ZamerNove(self)

    async def spusti(self) -> None:
        ulozene = await self._sklad.async_load() or {}
        self.videne = set(ulozene["videne"]) if "videne" in ulozene else None
        self.vybavene, self.odmietnute = (set(ulozene.get(k) or ()) for k in ("vybavene", "odmietnute"))
        self.caka, self.otazky, self.zaradit = (dict(ulozene.get(k) or {}) for k in ("caka", "otazky", "zaradit"))
        intent.async_register(self.hass, self.zamer)
        self.hass.bus.async_listen(UDALOST, self.odpoved_z_telefonu)
        self.hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, self._zmena_registra)
        self.hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, self._zmena_registra)
        self._oprava()

    def _uloz(self) -> None:
        self._sklad.async_delay_save(lambda: {
            **({} if self.videne is None else {"videne": sorted(self.videne)}), "vybavene": sorted(self.vybavene),
            "odmietnute": sorted(self.odmietnute), "caka": self.caka, "otazky": self.otazky, "zaradit": self.zaradit}, 1)
        self._oprava()

    # --- kedy sa pozrieť ----------------------------------------------------------------------------------

    @callback
    def _zmena_registra(self, udalost) -> None:
        """Pribudla entita, alebo človek sám zaradil niečo, na čo sa dom pýta."""
        if udalost.data.get("action") == "create" or self.caka and "area_id" in (udalost.data.get("changes") or ()):
            self._pokusy = 0
            self._naplanuj()

    def _naplanuj(self, za: float = UTICHNE) -> None:
        teraz = self.hass.loop.time()
        self._prve = teraz if self._prve is None else self._prve
        self._poradie += 1
        async_call_later(self.hass, max(min(za, self._prve + NAJNESKOR - teraz), 0), partial(self._utichlo, self._poradie))

    @callback
    def _utichlo(self, cislo: int, _cas=None) -> None:
        if cislo == self._poradie:                      # ozvala sa posledná zmena, staršie už netreba
            self._prve = None
            self.hass.async_create_task(self.prezri())

    async def prezri(self, *_) -> None:
        """Čo pribudlo od poslednej kontroly, dostane hlas a dom sa opýta na miestnosť."""
        async with self._zamok:
            try:
                if self._domov._straz_plati():          # bez strážcu sa hlasu neponúka nič
                    await self._prezri(self._domov.strazca.dom())
            except Exception:
                _LOGGER.exception("Nové zariadenia sa nepodarilo prezrieť, skúsi to časovač")

    async def _prezri(self, dom) -> None:
        register = list(er.async_get(self.hass).entities.values())
        if self.videne is None:                         # čo dom mal pred týmto programom, na to sa nepýta
            self.videne = {cislo for e in register for cislo in (e.id, e.device_id) if cislo}
            self._uloz()
            return
        neznama = [e for e in register if e.id not in self.videne and e.entity_id.partition(".")[0] in DOMENY
                   and not self._bez_miesta(e)]
        podla: dict = {}
        for e in neznama:
            if self._vidno(dom, e.entity_id):
                podla.setdefault(e.device_id or e.id, []).append(e)
        nove = []
        for cislo, entity in podla.items():
            self.vybavene |= {e.id for e in entity}
            if cislo not in self.videne:
                nove.append(self._kus(dom, cislo, entity))
            elif cislo in self.caka:                    # to hlavné sa ozvalo až teraz, napríklad svetlo po snímači
                cele = self._kus(dom, cislo, [e for e in self._entity(cislo) if self._vidno(dom, e.entity_id)])
                self.caka[cislo].update({k: cele[k] for k in ("druh", "citlive", "neznamy")})
            elif cislo not in self.odmietnute and (oblast := self._oblast(cislo)):
                self._do_modulov(dom, entity, oblast)   # známe zariadenie dostalo ďalšiu časť, na nič sa nepýta
            if cislo not in self.odmietnute:
                self._daj_hlasu(dom, entity)
        self.videne |= {cislo for entity in podla.values() for e in entity for cislo in (e.id, e.device_id) if cislo}
        self.caka.update({k["id"]: k for k in nove})
        for cislo in [c for c in self.caka if not self._entity(c)]:       # medzitým ho niekto z Home Assistanta odstránil
            del self.caka[cislo]
        await self._pokracuj(dom, [k for k in self.caka.values() if k in nove or self._chyba(k) != k["pytane"]], ohlas=True)
        if self._pokusy < POKUSOV and any(e.entity_id not in dom.atributy and not dom.entity[e.entity_id].get("disabled_by")
                                          for e in neznama if e.entity_id in dom.entity):
            self._pokusy += 1
            self._naplanuj(ZNOVA)                       # entita už je, svoj stav ešte neohlásila

    # --- jeden kus ------------------------------------------------------------------------------------------

    def _bez_miesta(self, e) -> bool:
        """Telefón chodí s človekom a predpoveď počasia či cena elektriny v žiadnej miestnosti nie je. Na ne sa nepýta."""
        zariadenie = dr.async_get(self.hass).async_get(e.device_id) if e.device_id else None
        return getattr(e, "platform", None) == "mobile_app" or getattr(zariadenie, "entry_type", None) == "service"

    @staticmethod
    def _vidno(dom, eid: str) -> bool:
        return dom.bezna(eid) and druh_entity(dom, eid) is not None and not eid.partition(".")[2].startswith(JADRO)

    def _entity(self, cislo: str) -> list:
        """Entity zariadenia alebo jediná entita bez zariadenia. Podľa čísla, meno sa medzitým mohlo zmeniť."""
        return [e for e in er.async_get(self.hass).entities.values() if cislo in (e.device_id, e.id)]

    def _oblast(self, cislo: str) -> str | None:
        return next((o for e in self._entity(cislo) if (o := er.async_get_effective_area_id(self.hass, e))), None)

    @staticmethod
    def _kus(dom, cislo: str, entity: list) -> dict:
        eid = min((e.entity_id for e in entity), key=lambda eid: (PORADIE[druh_entity(dom, eid)], eid))
        z = dom.zariadenia.get(cislo) or {}
        return {"id": cislo, "meno": z.get("name_by_user") or z.get("name") or dom.meno(eid), "druh": druh_entity(dom, eid),
                "citlive": bool(dom.druhy.get(eid)), "neznamy": eid in dom.nezname(), "ucel": None, "svieti": None, "pytane": ""}

    def _chyba(self, kus: dict) -> str:
        """Na čo sa pri ňom ešte treba opýtať. Prázdne znamená, že je zaradený."""
        if not self._oblast(kus["id"]):
            return "izba"
        if kus["neznamy"] and not kus["ucel"]:
            return "ucel"
        return "svieti" if self.moze_svietit(kus) and kus["svieti"] is None else ""

    def moze_svietit(self, kus: dict) -> bool:
        """Snímač pohybu vie rozsvecovať, len keď má dom modul svetlá. V spálni to nechce každý, preto sa na to pýta."""
        return kus["druh"] in POHYB and self.hass.services.has_service("script", "redimo_domov_svetla_zhasni")

    def _daj_hlasu(self, dom, entity: list, kus: dict | None = None) -> None:
        """Bežné zariadenie hneď, ako ho ponúka Home Assistant. Po odpovedi človeka (`kus`) aj iný druh, ktorý dom vie ovládať.
        Citlivé ani to, o čom sa nevie, čo spína, nikdy."""
        nezname = set() if kus and kus["ucel"] in ("svetlo", "bezne") else dom.nezname()
        for eid in (e.entity_id for e in entity):
            if not dom.druhy.get(eid) and eid not in nezname and (dom.predvolena(eid) or kus and self._vidno(dom, eid)):
                async_expose_entity(self.hass, "conversation", eid, True)

    def _do_modulov(self, dom, entity: list, oblast: str, kus: dict | None = None) -> None:
        """Zoznam pre stroj mozog. Citlivé zariadenie do modulu nikdy nejde samo."""
        kus = kus or {}
        for e in entity:
            if self._vidno(dom, e.entity_id) and not dom.druhy.get(e.entity_id):
                svetlo = e.entity_id.startswith("switch.") and (
                    kus.get("ucel") == "svetlo" or not kus.get("ucel") and SVETLO.search(_norm(dom.meno(e.entity_id))))
                self.zaradit[e.id] = {"oblast": oblast, "svieti": bool(kus.get("svieti")),
                                      "trieda": "svetlo" if svetlo else dom._trieda(e.entity_id) or ""}

    async def _pokracuj(self, dom, kusy: list, ohlas: bool = False) -> None:
        """Hotové kusy dokončí, pri ostatných položí jednu ďalšiu otázku za všetky, ktorým chýba to isté."""
        hotove, treba = [], {}
        for k in kusy:
            if co := self._chyba(k):
                treba.setdefault(co, []).append(k)
                continue
            entity = self._entity(k["id"])
            if k["ucel"] != "ine":
                self._daj_hlasu(dom, entity, k)
                self._do_modulov(dom, entity, self._oblast(k["id"]), k)
            del self.caka[k["id"]]
            hotove.append(k)
        if self.zaradit:
            self.hass.async_create_task(self._zavolaj_mozog())
        for cislo in [c for c, o in self.otazky.items() if not set(o["kusy"]) & set(self.caka)]:
            self._skonci_otazku(cislo)
        if hotove and ohlas:                            # miestnosť vybral človek už pri pridávaní, netreba sa pýtať
            await self._posli_vsetkym(self._veta_hotovo(hotove), DOMENA + "_nove")
        for co, ich in treba.items():
            await self._opytaj(co, ich)
        self._uloz()

    # --- otázka ----------------------------------------------------------------------------------------------

    def izby(self, kusy: list = ()) -> list:
        """[(oblasť, meno)]: najprv miestnosť, ktorú má nové zariadenie v mene, potom ostatné z profilu a z Home Assistanta."""
        oblasti, z_profilu = {o.id: o.name for o in ar.async_get(self.hass).async_list_areas()}, self._z_profilu()
        mena = {o: m["nazov"] for o, m in z_profilu.items() if o in oblasti}
        mena.update(sorted(((o, m) for o, m in oblasti.items() if o not in mena), key=lambda x: _norm(x[1])))
        slova = [s for k in kusy for s in zi._slova(k["meno"])]
        return sorted(mena.items(), key=lambda x: not any(zi._zhoda(s, i) is not None for s in slova for i in zi._slova(x[1])))

    def _z_profilu(self) -> dict:
        return self._domov.vybavenie.nastavenie.miestnosti if self._domov.vybavenie else {}

    def _telefony(self) -> dict:
        """Správcovia domácnosti s telefónom: {osoba: (účet, telefóny)}."""
        v = self._domov.vybavenie
        return {o: t for o, t in v.telefony().items() if o in v._vlastnici()} if v else {}

    def _tlacidla(self, cislo: str, o: dict, telefon: str) -> list:
        zaznam = self.hass.data["mobile_app"]["config_entries"].get(telefon)
        miesto = 10 if zaznam is not None and str(zaznam.data.get("os_name")).lower() in ("ios", "ipados") else 3
        if o["co"] == "izba":
            mena, nie = dict(self.izby()), [("nie", "Nepoužívať")]
            volby = [(IZBA + oblast, mena.get(oblast, oblast)) for oblast in o["izby"]]
            if len(volby) < miesto:
                volby += nie
            else:                                       # Android ukáže len tri tlačidlá; odmietnuť sa dá hlasom a v Opravách
                nie = nie if miesto > 3 else []
                volby = [*volby[:miesto - 1 - len(nie)], ("ina", "Iná miestnosť"), *nie]
        elif o["co"] == "svieti":
            volby = [("ano", "Áno"), ("ne", "Nie")]
        else:                                           # pri viacerých vypínačoch by jedno tlačidlo nestačilo
            volby = list(UCELY.items()) if len(o["kusy"]) == 1 else []
        # Otázka sa môže rozšíriť, kým je na telefóne ešte stará správa. Tlačidlo preto nesie miestnosť, nie jej poradie, a koľko
        # zariadení v správe bolo.
        return [{"action": f"{PREDPONA}{cislo}_{len(o['kusy'])}_{kod}", "title": meno,
                 **({"behavior": "textInput"} if kod == "ina" else {})} for kod, meno in volby]

    async def _opytaj(self, co: str, kusy: list) -> None:
        teraz = dt_util.utcnow()
        cislo = next((c for c, o in self.otazky.items() if o["co"] == co == "izba" and (
            teraz - datetime.fromisoformat(o["cas"])).total_seconds() < SPOLU), None)
        if cislo:                                       # integrácia ešte len pridáva, na telefóne sa tá istá správa len doplní
            kusy = [k for k in self.caka.values() if k["id"] in self.otazky[cislo]["kusy"] or k in kusy]
        else:
            cislo = self._nahoda(8)
        bolo = self.otazky.get(cislo, {}).get("kusy", [])                   # nové ide až za ne, staré tlačidlo ráta od začiatku
        o = self.otazky[cislo] = {"co": co, "kusy": list(dict.fromkeys([*bolo, *(k["id"] for k in kusy)])),
                                  "cas": teraz.isoformat(),
                                  "izby": [oblast for oblast, _ in self.izby(kusy)] if co == "izba" else []}
        for k in kusy:
            k["pytane"] = co
        veta, viac = self._veta_otazky(co, kusy), len(kusy) > 1
        if not await self._posli_vsetkym(veta, f"{DOMENA}_nove_{cislo}", lambda t: self._tlacidla(cislo, o, t), viac):
            persistent_notification.async_create(self.hass, f"{veta} Odpovedzte {V_APLIKACII}", title=self._titul(viac))
        if co == "izba" and len(kusy) <= POVEDZ and not je_ticho(self.hass) and self._domov.vybavenie:
            self.hass.async_create_task(self._domov.vybavenie.povedz(
                "dom", f"{veta} Povedzte mi napríklad: nové zariadenie je v kuchyni."))

    @staticmethod
    def _titul(viac: bool) -> str:
        return "Nové zariadenia" if viac else "Nové zariadenie"

    def _veta_otazky(self, co: str, kusy: list) -> str:
        su, viac = predstav(kusy), len(kusy) > 1
        if co == "ucel":
            return (f"Neviem, čo ovládajú: {su}. Povedzte mi to {V_APLIKACII}" if viac
                    else f"Neviem, čo ovláda {su}. Čo na ňom je?")
        if co == "svieti":
            return f"{'Majú' if viac else 'Má'} {su} rozsvecovať svetlo, keď niekto vojde?"
        veta = f"Pribudlo: {su}. " + (
            f"Ak je všetko v jednej miestnosti, vyberte ju. Inak to zaraďte po jednom {V_APLIKACII}" if viac
            else "V ktorej miestnosti je?")
        citlive = [k for k in kusy if k["citlive"]]
        return f"{veta} {CITLIVE.format(predstav(citlive))}" if citlive else veta

    async def _posli_vsetkym(self, text: str, znacka: str, tlacidla=None, viac: bool = False) -> bool:
        """Správa na telefóny správcov. Ťuknutie na ňu otvorí Opravy, kde je tá istá otázka so všetkými miestnosťami."""
        data, von = {"tag": znacka, "clickAction": "/config/repairs", "url": "/config/repairs"}, []
        for telefon in (t for _, telefony in self._telefony().values() for t in telefony):
            von.append(await self._domov.vybavenie._posli(
                telefon, text, self._titul(viac), {**data, **({"actions": tlacidla(telefon)} if tlacidla else {})}))
        return any(von)

    def _skonci_otazku(self, cislo: str) -> None:
        del self.otazky[cislo]
        for _, telefony in self._telefony().values():
            for telefon in telefony:
                self.hass.async_create_task(self._domov.vybavenie._posli(
                    telefon, "clear_notification", data={"tag": f"{DOMENA}_nove_{cislo}"}))

    def _oprava(self) -> None:
        """Otázka čaká aj v Opravách, kým ju niekto nevybaví. Po reštarte ju tam treba dať znova."""
        if self.caka:
            async_create_issue(self.hass, DOMENA, OPRAVA, is_fixable=True, severity=IssueSeverity.WARNING, translation_key=OPRAVA,
                               translation_placeholders={"co": predstav(list(self.caka.values()))})
        else:
            async_delete_issue(self.hass, DOMENA, OPRAVA)

    # --- odpoveď ---------------------------------------------------------------------------------------------

    async def odpovedz(self, cisla: list, oblast: str | None = None, ucel: str | None = None, svieti: bool | None = None) -> str:
        """Človek odpovedal, nech je to tlačidlom, formulárom alebo hlasom. Vráti vetu, ako to dopadlo."""
        async with self._zamok:
            kusy, dom = [self.caka[c] for c in cisla if c in self.caka], self._domov.strazca.dom()
            if not kusy:
                return VYBAVENE
            try:
                for k in kusy if oblast else ():
                    self._presun(k["id"], oblast)
            except Exception:                           # Home Assistant zmenil register; hlas zariadenie pozná aj bez miestnosti
                _LOGGER.exception("Miestnosť nového zariadenia sa nepodarilo zapísať")
                return NEZAPISANE
            for k in kusy:
                k["ucel"] = ucel if ucel and k["neznamy"] else k["ucel"]
                k["svieti"] = svieti if svieti is not None and k["druh"] in POHYB else k["svieti"]
            await self._pokracuj(dom, kusy)
            return self._veta_hotovo(kusy)

    def _presun(self, cislo: str, oblast: str) -> None:
        bez_zariadenia = [e for e in self._entity(cislo) if e.device_id is None]
        for e in bez_zariadenia:
            er.async_get(self.hass).async_update_entity(e.entity_id, area_id=oblast)
        if not bez_zariadenia:
            register = dr.async_get(self.hass)          # časť viacnásobného vypínača je v registri zvlášť
            cast = isinstance(register.async_get(cislo), getattr(dr, "ChildDeviceEntry", ()))
            (register.async_update_child_device if cast else register.async_update_device)(device_id=cislo, area_id=oblast)

    async def odmietni(self, cisla: list) -> str:
        """Hlas ho nedostane, do modulov nejde a dom ho už neponúkne."""
        async with self._zamok:
            kusy = [self.caka.pop(c) for c in cisla if c in self.caka]
            for k in kusy:
                self.odmietnute.add(k["id"])
                for e in self._entity(k["id"]):
                    async_expose_entity(self.hass, "conversation", e.entity_id, False)
            await self._pokracuj(None, [])
            return f"Dobre, {predstav(kusy)} používať nebudem." if kusy else VYBAVENE

    def _veta_hotovo(self, kusy: list) -> str:
        mena, casti = dict(self.izby()), []
        for oblast in dict.fromkeys(self._oblast(k["id"]) for k in kusy):
            ich = [k for k in kusy if self._oblast(k["id"]) == oblast]
            casti.append(f"{mena.get(oblast) or 'Bez miestnosti'}: {predstav(ich)}.")
        pozna, citlive = ([k for k in kusy if k["citlive"] is c and k["ucel"] != "ine" and not (k["neznamy"] and not k["ucel"])]
                          for c in (False, True))
        if pozna:
            casti.append("Hlas to už pozná.")
        if citlive:
            casti.append(CITLIVE.format(predstav(citlive)))
        if ine := [k for k in kusy if k["ucel"] == "ine"]:
            casti.append(f"Hlas ovládať nebude: {predstav(ine)}. Ak to otvára dom, púšťa vodu alebo zapína ohrev, povedzte to "
                         "agentovi.")
        return " ".join(casti)

    def najdi_izbu(self, text: str) -> str | None:
        """Oblasť podľa id z profilu alebo podľa mena, aj skloňovaného: „v kuchyni“."""
        izby, z_profilu = self.izby(), self._z_profilu()
        for oblast, meno in izby:
            if text in (oblast, (z_profilu.get(oblast) or {}).get("id")) or _norm(text) == _norm(meno):
                return oblast
        najdene = []
        for oblast, meno in izby:
            rozdiely = [min((z for s in zi._slova(text) if (z := zi._zhoda(s, i)) is not None), default=None)
                        for i in zi._slova(meno)]
            if rozdiely and None not in rozdiely:
                najdene.append((-len(rozdiely), sum(rozdiely), oblast))
        return min(najdene)[2] if najdene else None

    async def odpoved_z_telefonu(self, udalost) -> None:
        znacka, ucet = udalost.data.get("action"), udalost.context.user_id
        if not isinstance(znacka, str) or not znacka.startswith(PREDPONA):
            return
        telefony = next((t for jeho, t in self._telefony().values() if jeho == ucet), None)
        if telefony is None:
            _LOGGER.warning("Na otázku o novom zariadení odpovedal účet, ktorý správcom nie je")
            return
        cislo, _, zvysok = znacka[len(PREDPONA):].partition("_")
        kolko, _, volba = zvysok.partition("_")
        veta = await self._z_tlacidla(self.otazky.get(cislo), kolko, volba, str(udalost.data.get("reply_text") or "").strip())
        if veta:
            for telefon in telefony:
                await self._domov.vybavenie._posli(telefon, veta, MENO, {"tag": DOMENA + "_nove"})

    async def _z_tlacidla(self, o: dict | None, kolko: str, volba: str, text: str) -> str:
        if o is None:
            return VYBAVENE
        kusy = o["kusy"][:int(kolko)] if kolko.isdecimal() else []          # len to, čo bolo v správe s týmto tlačidlom
        if volba == "nie":
            return await self.odmietni(kusy)
        if o["co"] == "svieti":
            return await self.odpovedz(kusy, svieti=volba == "ano")
        if o["co"] == "ucel":
            return await self.odpovedz(kusy, ucel=volba) if volba in UCELY else ""
        if volba == "ina":
            oblast = self.najdi_izbu(text)
            return await self.odpovedz(kusy, oblast) if oblast else NEPOZNAM.format(text)
        oblast = volba.removeprefix(IZBA)
        return await self.odpovedz(kusy, oblast) if oblast in dict(self.izby()) else NEZAPISANE

    async def hlasom(self, izba: str, co: str, kontext) -> str:
        """„Nové svetlo je v kuchyni.“ Ktoré, povie druh alebo meno; keď čaká jediné, netreba nič."""
        if (c := self._domov.clenovia) is not None and not c.smie_ucet(kontext.user_id, "zariadenia"):
            raise zi.Odmietnutie(zi.NESMIE)
        caka = [k for k in self.caka.values() if self._chyba(k) == "izba"]
        slova = [s for s in zi._slova(co) if not s.startswith(("nov", "zariaden"))]
        vsetky = any(s.startswith("vset") for s in slova)
        if slova and not vsetky:
            caka = [k for k in caka if self._sedi(k, slova)]
            vsetky = any(_norm(DRUHY[k["druh"]][1]) in _norm(co) for k in caka)     # „nové svetlá“ sú všetky, „nové svetlo“ jedno
        if not caka:
            raise zi.Nenajdene(NIC_NOVE)
        if len(caka) > 1 and not vsetky:
            raise zi.Odmietnutie(f"Je ich viac: {predstav(caka)}. Povedzte aj, ktoré myslíte.")
        if izba == "-":
            return await self.odmietni([k["id"] for k in caka])
        if any(k["citlive"] for k in caka):
            raise zi.Odmietnutie(f"{predstav([k for k in caka if k['citlive']])} zaradí správca v telefóne alebo v aplikácii.")
        if not (oblast := self.najdi_izbu(izba)):
            raise zi.Odmietnutie(f"Miestnosť {izba} nepoznám.")
        return await self.odpovedz([k["id"] for k in caka], oblast)

    @staticmethod
    def _sedi(kus: dict, slova: list) -> bool:
        jeho = zi._slova(f"{DRUHY[kus['druh']][0]} {kus['meno']}")
        return all(any(zi._zhoda(s, i) is not None for i in jeho) for s in slova)

    # --- stroj mozog: zaradenie do modulov -------------------------------------------------------------------------

    async def _zavolaj_mozog(self) -> None:
        """Mozog si zoznam vyzdvihne sám. Keď práve neodpovedá, urobí to jeho časovač."""
        try:
            await self._domov.clenovia.zavolaj("zariadenia")
        except (zi.Odmietnutie, AttributeError):
            pass

    def stav(self) -> dict:
        mena = {e.id: e.entity_id for e in er.async_get(self.hass).entities.values()}
        return {"vybavene": sorted(self.vybavene & set(mena)),
                "zaradit": [{"entita": mena[c], **z} for c, z in self.zaradit.items() if c in mena]}

    async def zaradene(self, entity: list, moduly: list, ok: bool) -> None:
        """Mozog skončil. Človek sa dozvie, v čom ešte zariadenie funguje, alebo že sa to nepodarilo."""
        mena = {e.id: e.entity_id for e in er.async_get(self.hass).entities.values()}
        self.zaradit = {c: z for c, z in self.zaradit.items() if mena.get(c) not in (*entity, None)}
        self._uloz()
        if ok and moduly:
            await self._posli_vsetkym(f"Nové zariadenia už používajú aj moduly: {', '.join(moduly)}.", DOMENA + "_nove")
        elif not ok:
            await self._posli_vsetkym("Nové zariadenie hlas pozná, ale moduly sa nepodarilo obnoviť. Povedzte agentovi, nech "
                                      "spustí krok 09-moduly.", DOMENA + "_nove")


class ZamerNove(Zamer):
    """„Nové svetlo je v kuchyni.“ Pre AI sa ponúka, len kým je sa na čo pýtať."""

    def __init__(self, nove: Nove):
        super().__init__(None, "RedimoDomovNoveKde", POPIS_NOVE, {})
        self._nove = nove

    @property
    def slot_schema(self) -> dict:
        return {probatio.Required("izba", description=POPIS_IZBY): str, probatio.Optional("ktore", description=POPIS_KTORE): str}

    def da_sa(self) -> bool:
        return bool(self._nove.caka)

    async def _vybav(self, sloty: dict, intent_obj) -> str:
        return await self._nove.hlasom(sloty["izba"], sloty.get("ktore", ""), intent_obj.context)


# --- príkazy stroja mozog -------------------------------------------------------------------------------------------


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): f"{DOMENA}/nove"})
@websocket_api.async_response
async def _ws_nove(hass, connection, msg) -> None:
    """Časovač pre istotu: keby udalosť nikto nepočul, dom si nové zariadenia všimne teraz."""
    domov = hass.data[DOMENA]
    await domov.nove.prezri()
    connection.send_result(msg["id"], {**domov.nove.stav(), "meno": bool(domov.meno and domov.meno.zmena)})


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): f"{DOMENA}/nove_zaradene", probatio.Required("entity"): [str],
                                  probatio.Required("moduly"): [str], probatio.Required("ok"): bool})
@websocket_api.async_response
async def _ws_zaradene(hass, connection, msg) -> None:
    await hass.data[DOMENA].nove.zaradene(msg["entity"], msg["moduly"], msg["ok"])
    connection.send_result(msg["id"])


PRIKAZY = (_ws_nove, _ws_zaradene)
