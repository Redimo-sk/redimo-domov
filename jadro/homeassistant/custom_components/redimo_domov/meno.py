"""Meno asistentky: „ako sa voláš?“, „odteraz sa voláš Iris“ a „vyber si meno sama“.

Hlas o zmenu len požiada. Platiť začne, až keď ju správca potvrdí v telefóne: každý telefón má vlastné tajné tlačidlá, platia päť
minút a na jeden raz. Či sa meno dá použiť, posúdi stroj mozog podľa profilu, tu sa pridá len to, čo vie Home Assistant: mená
zariadení a miestností. Potvrdené meno si mozog vyzdvihne, zapíše ho do profilu a roznesie (kardea_meno.py).

Hlasová jednotka počúva len na slová, pre ktoré má model. Na čo počúva teraz, sa vždy číta priamo z nej, aby dom nikdy nesľúbil
oslovenie, na ktoré sa nikto neozve.
"""
from __future__ import annotations

import asyncio
import logging
import re
import secrets
from functools import partial

import probatio
from homeassistant.components import conversation, websocket_api
from homeassistant.components.assist_pipeline import async_get_pipeline
from homeassistant.components.logbook import async_log_entry
from homeassistant.core import Context, callback
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er, intent
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store

from . import ziadosti as zi
from .triedenie import _norm
from .vybavenie import MENO, UDALOST, Zamer

_LOGGER = logging.getLogger(__name__)
DOMENA = "redimo_domov"
PREDPONA = "REDIMO_MENO_"                       # iná než pri žiadostiach, tie by jej tlačidlá brali za svoje
ZNACKA = DOMENA + "_meno"
PLATNOST = 300
CAKAJ_AI = 20
MIESTNA = "conversation.home_assistant"         # s ňou dom účet AI nemá
NA_VYBER = 3                                    # viac tlačidiel Android neukáže
# Rovnakú prosbu má kardea_meno.py, zhodu stráži test. Ide bežným rozhovorom, k nej teda aj jeho zadanie.
PROSBA = ("Vyber si meno, ktorým sa chceš volať ako hlasová asistentka v slovenskej domácnosti. Navrhni tri rôzne krátke ženské "
          "mená, každé z jedného slova, ktoré sa po slovensky ľahko vyslovuje. Odpovedz len tromi menami oddelenými čiarkou.")

BEZ_MOZGU = "Meno teraz zmeniť neviem, stroj mozog neodpovedá. Doterajšie platí ďalej. Skúste to o chvíľu."
BEZ_SPRAVCU = ("Zmenu mena potvrdzuje správca v telefóne a žiadny správca nemá v aplikácii Home Assistant telefón, na ktorý by "
               "žiadosť prišla. Meno ostáva.")
CAKA = "O novom mene už rozhoduje správca v telefóne. Počkajte, kým to potvrdí alebo zamietne."
ZAPISUJE = "Správca už potvrdil nové meno a práve sa zapisuje. O ďalšie môžete požiadať, keď bude hotové."
VELA = "Žiadostí o nové meno prišlo priveľa. Skúste to o desať minút."
NEDORUCENA = "Žiadosť o nové meno sa do telefónu správcu nepodarilo poslať. Meno ostáva."
NEPLATI = "Táto žiadosť už neplatí. Ak chcete meno zmeniť, povedzte to znova."
ZARIADENIE = "Tak sa volá zariadenie alebo miestnosť v dome a povely by sa plietli s menom asistentky."
POPIS_ZMENY = (
    "Požiada správcu domácnosti o potvrdenie nového mena asistentky, teda tvojho mena. Použi ho, len keď človek povie, ako sa máš "
    "odteraz volať, alebo že si máš meno vybrať sama. Meno sa nezmení hneď: platiť začne, až keď ho správca potvrdí v telefóne. "
    "Nikdy netvrď, že sa už voláš inak. Zopakuj odpoveď nástroja.")
POPIS_MENA = "Nové meno v prvom páde, tak ako ho povedal človek. Bez hodnoty, keď si ho máš vybrať sama."


def _uprav(meno: str) -> str:
    """„iris.“ z prepisu reči → „Iris“. Uberie sa len medzera a interpunkcia na konci. Iné znaky ostanú, aj značky a nový riadok,
    a odmietne ich kontrola mena."""
    text = re.sub(r"[.,!?…]+$", "", str(meno)[:80].strip(" ")).rstrip(" ")
    return " ".join(s[:1].upper() + s[1:].lower() for s in text.split(" "))


def _slova(text) -> set:
    return set(re.findall(r"[a-z0-9]+", _norm(text)))


class Meno:
    def __init__(self, hass, domov, nahoda=secrets.token_hex):
        self.hass, self._domov, self._nahoda = hass, domov, nahoda
        self._sklad = Store(hass, 1, ZNACKA)
        self._ziadost: dict | None = None               # čaká na správcu; len v pamäti, reštart ju zruší
        self._prijate: list = []
        self.zmena: dict | None = None                  # potvrdené meno, ktoré stroj mozog ešte nezapísal
        self.zamer, self._ako = ZamerMeno(self), ZamerAkoSaVolas(self)

    async def spusti(self) -> None:
        self.zmena = (await self._sklad.async_load() or {}).get("zmena")
        for zamer in (self.zamer, self._ako):
            intent.async_register(self.hass, zamer)
        self.hass.bus.async_listen(UDALOST, self.odpoved_z_telefonu)

    async def _uloz(self) -> None:
        """Hneď a naozaj: potvrdené meno nesmie zmiznúť, keď Home Assistant spadne skôr, než si ho mozog vyzdvihne."""
        await self._sklad.async_save({"zmena": self.zmena})

    # --- na čo jednotka naozaj počúva ------------------------------------------------------------------------

    def budiace_slova(self) -> list | None:
        """Slová, ktoré majú hlasové jednotky práve zapnuté. None, keď dom žiadnu jednotku nemá."""
        cast = self.hass.data.get("assist_satellite")
        jednotky = list(getattr(cast, "entities", ()))
        slova = []
        for jednotka in jednotky:
            try:
                nastavenie = jednotka.async_get_configuration()
                slova += [s.wake_word for s in nastavenie.available_wake_words if s.id in nastavenie.active_wake_words]
            except Exception as e:                      # jednotka ešte len nabieha alebo to nevie povedať
                _LOGGER.debug("Hlasová jednotka nepovedala, na čo počúva (%s)", type(e).__name__)
        return list(dict.fromkeys(slova)) if jednotky else None

    def oslovenie(self, meno: str) -> str:
        slova = self.budiace_slova()
        if slova is None:
            return f"Hlasovú jednotku v dome nemám. Keď pribudne, počúvať bude na svoje budiace slovo, nie na meno {meno}."
        if not slova:
            return "Na čo hlasová jednotka práve počúva, neviem zistiť. Na meno počúva, len keď preň má model."
        teraz = " a ".join(f"„{s}“" for s in slova)
        if any(_slova(meno) <= _slova(s) for s in slova):
            return f"Hlasová jednotka počúva na {teraz}."
        return f"Na meno {meno} hlasová jednotka zatiaľ nepočúva, nemá preň model. Teraz počúva na {teraz}."

    def predstav(self, meno: str, sama: bool) -> str:
        casti = [f"Volám sa {meno}.", *(["Meno som si vybrala sama."] if sama else []), self.oslovenie(meno)]
        if self.zmena and self.zmena["meno"] != meno:
            casti.append(f"Správca už potvrdil nové meno, {self.zmena['meno']}, a práve sa zapisuje.")
        return " ".join(casti)

    # --- žiadosť ------------------------------------------------------------------------------------------------

    def _spravcovia(self) -> dict:
        """{osoba: (účet, telefóny)}"""
        v = self._domov.vybavenie
        return {o: t for o, t in v.telefony().items() if o in v._vlastnici()} if v else {}

    async def _mozog(self, **polia) -> dict:
        try:
            return await self._domov.clenovia.zavolaj("meno", **polia)
        except (zi.Odmietnutie, AttributeError):
            raise zi.Odmietnutie(BEZ_MOZGU) from None

    def _v_dome(self, meno: str) -> bool:
        """Zariadenie alebo miestnosť s rovnakým menom, aj vypnuté alebo práve nedostupné. Profil pozná len entity, mená má Home
        Assistant."""
        entity = [e.extended_dict for e in er.async_get(self.hass).entities.values()]
        zariadenia = dr.async_get(self.hass).devices                       # v Home Assistante slovník podľa id
        mena = [s.name for s in self.hass.states.async_all()]
        mena += [m for e in entity for m in (e.get("name"), e.get("original_name"), *(e.get("aliases") or ()))]
        mena += [m for z in getattr(zariadenia, "values", lambda: zariadenia)() for m in (z.name, z.name_by_user)]
        mena += [o.name for o in ar.async_get(self.hass).async_list_areas()]
        return _norm(meno) in {_norm(m).strip() for m in mena if isinstance(m, str)}

    def _smie_ziadat(self, kontext) -> None:
        if (c := self._domov.clenovia) is not None and not c.smie_ucet(kontext.user_id, "zariadenia"):
            raise zi.Odmietnutie(zi.NESMIE)
        teraz = self.hass.loop.time()
        self._prijate = [t for t in self._prijate if teraz - t < zi.OKNO]
        if self._ziadost:
            raise zi.Odmietnutie(CAKA)
        if self.zmena is not None:                      # druhé potvrdenie by prvé potichu prepísalo
            raise zi.Odmietnutie(ZAPISUJE)
        if not self._spravcovia():
            raise zi.Odmietnutie(BEZ_SPRAVCU)
        if len(self._prijate) >= zi.NAJVIAC_ZA_OKNO:
            raise zi.Odmietnutie(VELA)

    async def poziadaj(self, meno: str, device_id: str | None, kontext) -> str:
        """„Odteraz sa voláš Iris.“ Vráti vetu, čo bude ďalej."""
        self._smie_ziadat(kontext)
        meno, moja = _uprav(meno), {"znacky": {}, "telefony": []}
        self._ziadost = moja                            # miesto je obsadené, kým meno posudzuje mozog
        try:
            posudok = await self._mozog(meno=meno)
            if posudok["teraz"] == meno:
                return f"To meno už mám. {self.oslovenie(meno)}"
            if chyba := posudok["chyba"] or (ZARIADENIE if self._v_dome(meno) else ""):
                raise zi.Odmietnutie(f"Toto meno použiť nemôžem. {chyba} Povedzte mi iné.")
            await self._posli([meno], False, self._odkial(device_id)[0])
        finally:
            if self._ziadost is moja:
                self._ziadost = None
        return f"Meno {meno} musí potvrdiť správca v telefóne, dovtedy ostáva doterajšie. {self.oslovenie(meno)}"

    async def vyber_si(self, device_id: str | None, kontext) -> str:
        """„Vyber si meno sama.“ AI môže chvíľu premýšľať, človek na ňu pri jednotke nečaká."""
        self._smie_ziadat(kontext)
        self._ziadost = {"znacky": {}, "telefony": []}  # miesto je obsadené, kým sa vyberá
        self.hass.async_create_task(self._vyber(*self._odkial(device_id)))
        return "Dobre, meno si vyberiem. Návrh príde správcovi do telefónu a platiť začne, až keď ho potvrdí."

    def _odkial(self, device_id: str | None) -> tuple:
        return self._domov.vybavenie._povod(device_id)

    async def _vyber(self, odkial: str, miestnost: str | None) -> None:
        try:
            odpoved = await self._opytaj_ai()
            mena = [m for m in (await self._mozog(odpoved=odpoved or ""))["mena"] if not self._v_dome(m)]
            await self._posli(mena[:1 if odpoved is None else NA_VYBER], True, odkial)
        except zi.Odmietnutie as e:
            await self._nevyslo(miestnost, str(e))
        except Exception:
            _LOGGER.exception("Meno sa nepodarilo vybrať")
            await self._nevyslo(miestnost, "Meno sa mi vybrať nepodarilo, ostáva doterajšie.")

    async def _nevyslo(self, miestnost: str | None, veta: str) -> None:
        self._ziadost = None
        if not await self._domov.vybavenie.povedz(miestnost, veta):
            await self._domov.vybavenie._oznam(veta, None)

    async def _opytaj_ai(self) -> str | None:
        """Odpoveď účtu AI, prázdna, keď neodpovedal. None, keď ho domácnosť nemá."""
        try:
            agent = async_get_pipeline(self.hass, None).conversation_engine
            if agent in (None, MIESTNA):
                return None
        except Exception:
            return None
        try:
            async with asyncio.timeout(CAKAJ_AI):
                vysledok = await conversation.async_converse(
                    hass=self.hass, text=PROSBA, conversation_id=None, context=Context(), language="sk", agent_id=agent)
            return str(vysledok.response.speech["plain"]["speech"])
        except Exception as e:                          # bez odpovede sa vyberá zo zabudovaných mien
            _LOGGER.warning("Účet AI mená nenavrhol (%s)", type(e).__name__)
            return ""

    # --- telefón správcu --------------------------------------------------------------------------------------------

    def _tlacidla(self, mena: list, z: dict, osoba: str, ucet: str, telefon: str) -> list:
        """Jedno meno má Potvrdiť a Zamietnuť. Pri troch je tlačidlom každé meno a odmietnuť sa dá len tam, kde sa zmestí viac."""
        def znacka(meno):
            z["znacky"][nova := PREDPONA + self._nahoda(16)] = osoba, ucet, meno
            return nova
        nie = {"action": znacka(None), "title": "Zamietnuť", "destructive": True}
        if len(mena) == 1:
            return [{"action": znacka(mena[0]), "title": "Potvrdiť", "authenticationRequired": True}, nie]
        zaznam = self.hass.data["mobile_app"]["config_entries"].get(telefon)
        ios = zaznam is not None and str(zaznam.data.get("os_name")).lower() in ("ios", "ipados")
        return [*({"action": znacka(m), "title": m, "authenticationRequired": True} for m in mena), *([nie] if ios else [])]

    async def _posli(self, mena: list, sama: bool, odkial: str) -> None:
        if not mena:
            raise zi.Odmietnutie("Vhodné meno som nenašla. Povedzte mi ho vy.")
        z = self._ziadost = {"znacky": {}, "telefony": [], "sama": sama}
        if len(mena) == 1:
            text = f"Asistentka si vybrala nové meno: {mena[0]}." if sama else f"Nové meno asistentky má byť: {mena[0]}."
        else:
            text = f"Asistentka si má vybrať meno a navrhuje: {', '.join(mena)}. Jedno potvrďte. Keď nechcete žiadne, správu zavrite."
        text += f" Odkiaľ prišla žiadosť: {odkial}. Platí 5 minút. {self.oslovenie(mena[0]) if len(mena) == 1 else self._na_mena()}"
        ulohy = []
        for osoba, (ucet, telefony) in self._spravcovia().items():
            for telefon in telefony:
                z["telefony"].append(telefon)
                data = {"tag": ZNACKA, "ttl": 0, "priority": "high", "timeout": PLATNOST, "visibility": "secret",
                        "push": {"interruption-level": "time-sensitive"},
                        "actions": self._tlacidla(mena, z, osoba, ucet, telefon)}
                ulohy.append(self._domov.vybavenie._posli(telefon, text, "Meno asistentky", data))
        self._prijate.append(self.hass.loop.time())
        async_call_later(self.hass, PLATNOST, partial(self._vyprsala, z))
        if not any(await asyncio.gather(*ulohy)) and self._ziadost is z:
            self._ziadost = None
            raise zi.Odmietnutie(NEDORUCENA)

    def _na_mena(self) -> str:
        slova = self.budiace_slova()
        teraz = f" Teraz počúva na {' a '.join(f'„{s}“' for s in slova)}." if slova else ""
        return f"Hlasová jednotka počúva len na slová, pre ktoré má model, na nové meno zatiaľ nie.{teraz}"

    @callback
    def _vyprsala(self, z: dict, _cas=None) -> None:
        if self._ziadost is z:
            self._ziadost = None
            self.hass.async_create_task(self._zmaz(z))

    async def _zmaz(self, z: dict) -> None:
        """Zmaže otázku z telefónov. Odpoveď má rovnakú značku, preto ide až po tomto, inak by zmizla s otázkou."""
        await asyncio.gather(*(self._domov.vybavenie._posli(t, "clear_notification", data={"tag": ZNACKA}) for t in z["telefony"]))

    async def odpoved_z_telefonu(self, udalost) -> None:
        znacka, ucet = udalost.data.get("action"), udalost.context.user_id
        if not isinstance(znacka, str) or not znacka.startswith(PREDPONA):
            return
        z, spravcovia = self._ziadost, self._spravcovia()
        osoba, jej_ucet, meno = (z or {"znacky": {}})["znacky"].get(znacka, (None, None, None))
        pouzivatel = await self.hass.auth.async_get_user(ucet) if ucet else None
        jeho = next((t for u, t in spravcovia.values() if ucet and u == ucet), None)
        if jeho is None or pouzivatel is None or not pouzivatel.is_active or osoba and jej_ucet != ucet:
            _LOGGER.warning("Na meno asistentky odpovedal účet, ktorý o ňom rozhodovať nesmie")
            return
        if osoba is None or self._ziadost is not z:     # vypršala, alebo medzitým rozhodol iný správca
            await self._napis(jeho, NEPLATI)
            return
        self._ziadost = None
        if meno is None:
            await self._zmaz(z)
            await self._napis(jeho, "Meno ostáva, aké bolo.")
            return
        kto = self._domov.vybavenie._meno(osoba)
        async_log_entry(self.hass, MENO, f"Nové meno asistentky: {meno}. Potvrdenie: {kto}.", DOMENA, None, udalost.context)
        self.zmena = {"id": self._nahoda(8), "meno": meno, "vybrala_sama": z["sama"]}
        await self._uloz()
        await self._zmaz(z)
        await self._napis(jeho, f"Potvrdené: {meno}. Meno sa zapisuje do celého domu, trvá to niekoľko minút. Keď bude hotové, "
                                "napíšem.")
        await self._zavolaj_mozog()

    async def _napis(self, telefony: list, text: str) -> None:
        for telefon in telefony:
            await self._domov.vybavenie._posli(telefon, text, MENO, {"tag": ZNACKA})

    async def _zavolaj_mozog(self) -> None:
        """Mozog si meno vyzdvihne sám. Keď práve neodpovedá, urobí to jeho časovač."""
        try:
            await self._domov.clenovia.zavolaj("zariadenia")
        except (zi.Odmietnutie, AttributeError):
            pass

    async def hotovo(self, id: str, ok: bool, veta: str, caka: bool = False) -> None:
        """Mozog skončil. Medzitým mohol správca potvrdiť iné meno, to si mozog vyzdvihne zvlášť."""
        if self.zmena is None or self.zmena["id"] != id:
            return
        if caka:
            await self._domov.vybavenie._oznam(veta, None)
            return
        meno, self.zmena = self.zmena["meno"], None
        await self._uloz()
        await self._domov.vybavenie._oznam(f"Odteraz sa volám {meno}. {self.oslovenie(meno)}" if ok else veta, None)


class ZamerMeno(Zamer):
    """„Odteraz sa voláš Iris.“ „Vyber si meno sama.“ Rovnaký nástroj má AI, potvrdzuje vždy správca."""

    def __init__(self, meno: Meno):
        super().__init__(None, "RedimoDomovHlasNoveMeno", POPIS_ZMENY, {})
        self._meno = meno

    @property
    def slot_schema(self) -> dict:
        return {probatio.Optional("meno", description=POPIS_MENA): str}

    def da_sa(self) -> bool:
        return bool(self._meno._spravcovia())

    async def _vybav(self, sloty: dict, intent_obj) -> str:
        if meno := sloty.get("meno"):
            return await self._meno.poziadaj(meno, intent_obj.device_id, intent_obj.context)
        return await self._meno.vyber_si(intent_obj.device_id, intent_obj.context)


class ZamerAkoSaVolas(Zamer):
    """„Ako sa voláš?“ Meno z profilu nesie veta modulu hlas, na čo jednotka počúva, vie len Home Assistant. AI to nástrojom
    nedostane, svoje meno má v zadaní."""
    platforms = {DOMENA}

    def __init__(self, meno: Meno):
        super().__init__(None, "RedimoDomovHlasAkoSaVolas", "Povie, ako sa asistentka volá a na čo počúva hlasová jednotka.", {})
        self._meno = meno

    @property
    def slot_schema(self) -> dict:
        return {probatio.Required("meno"): str, probatio.Optional("sama"): str}

    async def _vybav(self, sloty: dict, intent_obj) -> str:
        return self._meno.predstav(sloty["meno"], sloty.get("sama") == "ano")


# --- príkazy stroja mozog -------------------------------------------------------------------------------------------


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): f"{DOMENA}/meno"})
@callback
def _ws_meno(hass, connection, msg) -> None:
    """Meno, ktoré správca potvrdil a mozog ho má zapísať."""
    connection.send_result(msg["id"], {"zmena": hass.data[DOMENA].meno.zmena})


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): f"{DOMENA}/meno_hotovo", probatio.Required("zmena"): str,
                                  probatio.Required("ok"): bool, probatio.Required("veta"): str,
                                  probatio.Optional("caka"): bool})
@websocket_api.async_response
async def _ws_hotovo(hass, connection, msg) -> None:
    await hass.data[DOMENA].meno.hotovo(msg["zmena"], msg["ok"], msg["veta"], msg.get("caka", False))
    connection.send_result(msg["id"])


PRIKAZY = (_ws_meno, _ws_hotovo)
