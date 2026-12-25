"""Formuláre v nastaveniach integrácie: členovia, domáca skupina a obnovovací kód (docs/CLENOVIA.md).

Formulár zmenu len navrhne. Platí, až keď ju správca, ktorý ho vyplnil, potvrdí vo svojom telefóne. Kto je správcom len v
Home Assistante, nie v domácnosti, ten tu nič nespustí a nikoho nevyruší.
"""
from __future__ import annotations

from datetime import datetime, timezone

import probatio
from homeassistant.config_entries import ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.http import current_request
from homeassistant.util import dt as dt_util

from . import ziadosti as zi

DOMAIN = "redimo_domov"
ULOHY = {"vlastnik": "Správca", "dospely": "Dospelý", "dieta": "Dieťa", "host": "Hosť", "technik": "Technik na opravy"}
STAVY = {"pozastavene": "pozastavený"}
NEZALOZENA = ("Domácnosť ešte nie je založená. V Proxmoxe otvorte stroj redimo-domov-mozog, záložku Console, a zadajte "
              "domov-clenovia zaloz.")
NEBEZI = "Časť Redimo Domov, ktorá spravuje členov, sa nespustila. Povedzte agentovi, nech spustí krok 08-hlas."
UZ_NIE_JE = "Tento človek už členom nie je."
NIE_SPRAVCA = "Členov a domácu skupinu mení len správca domácnosti. Váš účet medzi správcami nie je."


def _vyber(moznosti: dict, viac: bool = False):
    return selector.SelectSelector(selector.SelectSelectorConfig(
        options=[selector.SelectOptionDict(value=h, label=m) for h, m in moznosti.items()], multiple=viac,
        mode=selector.SelectSelectorMode.LIST if viac else selector.SelectSelectorMode.DROPDOWN))


def _na_cas(text: str | None) -> str | None:
    """Miestny čas z formulára na UTC v listine."""
    if not text:
        return None
    cas = datetime.fromisoformat(text)
    cas = cas if cas.tzinfo else cas.replace(tzinfo=dt_util.get_default_time_zone())
    return cas.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _z_casu(cas: str | None) -> str | None:
    return cas and datetime.fromisoformat(cas[:-1] + "+00:00").astimezone(
        dt_util.get_default_time_zone()).strftime("%Y-%m-%d %H:%M:%S")


class Tok(ConfigFlow, domain=DOMAIN):
    """Záznam integrácie vznikne sám pri štarte, človek nič nevypĺňa."""
    VERSION = 1

    async def async_step_import(self, udaje=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title="Redimo Domov", data={})

    async_step_user = async_step_import

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return Nastavenia()


class Nastavenia(OptionsFlow):
    _osoba = _zmena = _kod = _cakam = None

    # --- kto formulár vypĺňa ----------------------------------------------------------------------------------

    @property
    def _clenovia(self):
        return getattr(self.hass.data.get(DOMAIN), "clenovia", None)

    def _ja(self) -> dict | None:
        """Člen, ktorému patrí prihlásený účet. Zisťuje sa pri každom kroku, nie len pri otvorení."""
        ziadost = current_request.get()
        ucet = ziadost.get("hass_user") if ziadost is not None else None
        return self._clenovia.podla_uctu(ucet.id) if ucet is not None else None

    def _prekazka(self) -> str | None:
        c = self._clenovia
        if c is None:
            return NEBEZI
        if not c.plati():
            return NEZALOZENA
        ja = self._ja()
        return None if ja in c.spravcovia() else NIE_SPRAVCA

    def _koniec(self, veta: str):
        return self.async_abort(reason="koniec", description_placeholders={"veta": veta})

    def _formular(self, krok: str, polia: dict, chyba: str | None = None, **vety):
        return self.async_show_form(step_id=krok, data_schema=probatio.Schema(polia), errors={"base": "chyba"} if chyba else {},
                                    description_placeholders={"chyba": chyba or "", **vety})

    async def _navrhni(self, druh: str, polia: dict, krok=None):
        """Návrh pripraví a preverí stroj mozog, potom ide do telefónu človeka, ktorý formulár vyplnil."""
        if veta := self._prekazka():
            return self._koniec(veta)
        ja = self._ja()
        try:
            navrh = await self._clenovia.zavolaj("navrh", kto=ja["osoba"], druh=druh, polia=polia)
            self._zmena = await self._clenovia.ziadaj(**navrh)
        except zi.Odmietnutie as e:
            return krok(str(e)) if krok else self._koniec(str(e))
        return await self.async_step_potvrdenie()

    async def async_step_potvrdenie(self, udaje=None):
        if not self._zmena.hotovo.done():
            async def cakaj():
                await self._zmena.hotovo
            # Na človeka sa čaká minúty, štart ani vypnutie Home Assistanta to nesmie zdržať.
            self._cakam = self._cakam or self.hass.async_create_background_task(cakaj(), "redimo_domov_potvrdenie")
            return self.async_show_progress(step_id="potvrdenie", progress_action="potvrdenie", progress_task=self._cakam,
                                            description_placeholders={"veta": self._zmena.text})
        return self.async_show_progress_done(next_step_id="hotovo")

    async def async_step_hotovo(self, udaje=None):
        ano, veta = self._zmena.hotovo.result()
        return self._koniec(f"Hotovo. {veta}" if ano else veta)

    # --- menu ----------------------------------------------------------------------------------------------------

    async def async_step_init(self, udaje=None):
        c = self._clenovia
        if c is not None and c.plati() and (ja := self._ja()) and ja["ponuka"] and c.je_platny(ja) and not ja["zakladatel"]:
            return await (self.async_step_kod() if ja["spravca"] else self._prijmi(ja))
        if veta := self._prekazka():
            return self._koniec(veta)
        return self.async_show_menu(step_id="init", menu_options=[
            "clenovia", "telefon", "skupina", *(["kod"] if self._ja()["zakladatel"] else [])])

    async def _prijmi(self, ja: dict):
        """Nový správca ešte správou nie je, preto potvrdzuje len jej prijatie."""
        try:
            self._zmena = await self._clenovia.ziadaj(
                **await self._clenovia.zavolaj("navrh", kto=ja["osoba"], druh="prijmi", polia={}))
        except zi.Odmietnutie as e:
            return self._koniec(str(e))
        return await self.async_step_potvrdenie()

    # --- členovia ---------------------------------------------------------------------------------------------------

    async def async_step_clenovia(self, udaje=None):
        if veta := self._prekazka():
            return self._koniec(veta)
        if udaje is not None:
            self._osoba = udaje["clen"]
            return await (self.async_step_pridat() if self._osoba == "novy" else self.async_step_clen())
        ludia = {c["osoba"]: f"{c['meno']} ({STAVY.get(c['stav'], ULOHY[c['uloha']].lower())})"
                 for c in self._clenovia.clenovia()}
        return self._formular("clenovia", {probatio.Required("clen"): _vyber({"novy": "Pridať nového člena", **ludia})})

    def _miestnosti(self) -> dict:
        return {m["id"]: m["nazov"] for m in self._clenovia.nastavenie.miestnosti.values()}

    def _polia_clena(self, c: dict | None = None) -> dict:
        def predvolene(hodnota):
            return {"description": {"suggested_value": hodnota}} if hodnota else {}
        return {probatio.Required("uloha", **predvolene(c and c["uloha"])): _vyber(ULOHY),
                probatio.Optional("miestnosti", **predvolene(c and c["miestnosti"])): _vyber(self._miestnosti(), viac=True),
                probatio.Optional("do", **predvolene(c and _z_casu(c["do"]))): selector.DateTimeSelector()}

    @staticmethod
    def _clenstvo(udaje: dict, c: dict | None = None) -> dict:
        """Správca má vždy všetko, preto sa mu miestnosti ani koniec neposielajú. Jednotlivé práva formulár nemení."""
        spravca = udaje["uloha"] == "vlastnik"
        ostava = c is not None and c["uloha"] == udaje["uloha"]
        return {"uloha": udaje["uloha"], "miestnosti": None if spravca else udaje.get("miestnosti") or None,
                "od": c["od"] if ostava else None, "do": None if spravca else _na_cas(udaje.get("do")),
                "prava": c["prava"] if ostava else {}}

    def _novi(self) -> dict:
        """Osoby z Home Assistanta, ktoré ešte členmi nie sú."""
        ucty = {c["ucet"] for c in self._clenovia.clenovia()} - {None}
        return {s.entity_id: s for s in self.hass.states.async_all("person") if s.attributes.get("user_id") not in ucty}

    async def async_step_pridat(self, udaje=None, chyba=None):
        if veta := self._prekazka():
            return self._koniec(veta)
        novi = self._novi()
        if not novi:
            return self._koniec("V Home Assistante nie je nikto ďalší. Najprv ho pridajte v časti Nastavenia, Ľudia, a dovoľte "
                                "mu prihlásiť sa.")
        if udaje is not None and udaje["kto"] in novi:
            s = novi[udaje["kto"]]
            jeho = (s.entity_id, *(s.attributes.get("device_trackers") or ()))
            profil = next((o.id for o in self._clenovia.nastavenie.ludia if o.entita in jeho), None)
            polia = {"profil": profil, "meno": s.name[:80], "ucet": s.attributes.get("user_id"), **self._clenstvo(udaje)}
            return await self._navrhni("pridaj", polia, lambda e: self._pridat(novi, e))
        return self._pridat(novi)

    def _pridat(self, novi: dict, chyba=None):
        mena = {eid: s.name if s.attributes.get("user_id") else f"{s.name} (bez účtu, neprihlási sa)" for eid, s in novi.items()}
        return self._formular("pridat", {probatio.Required("kto"): _vyber(mena), **self._polia_clena()}, chyba)

    def _clen(self) -> dict | None:
        """Vybraný člen, kým ho medzitým neodobral iný správca."""
        return next((c for c in self._clenovia.clenovia() if c["osoba"] == self._osoba), None)

    async def async_step_clen(self, udaje=None):
        if (c := self._clen()) is None:
            return self._koniec(UZ_NIE_JE)
        moznosti = ["upravit", "vratit" if c["stav"] == "pozastavene" else "pozastavit", "odobrat", "zmenit_ucet",
                    "zabudnut_telefon"]
        moznosti += ["odovzdat"] if c["spravca"] and not c["zakladatel"] and self._ja()["zakladatel"] else []
        return self.async_show_menu(step_id="clen", menu_options=moznosti, description_placeholders={
            "meno": c["meno"], "uloha": STAVY.get(c["stav"], ULOHY[c["uloha"]].lower()),
            "miestnosti": ", ".join(self._miestnosti().get(m, m) for m in c["miestnosti"] or ()) or
            ("žiadne" if c["uloha"] == "dieta" else "všetky"), "do": _z_casu(c["do"]) or "bez konca",
            "ucet": "áno" if c["ucet"] else "nie", "telefon": "áno" if c["telefony"] else "nie"})

    async def async_step_upravit(self, udaje=None):
        if (c := self._clen()) is None:
            return self._koniec(UZ_NIE_JE)
        if udaje is None:
            return self._formular("upravit", self._polia_clena(c), meno=c["meno"])
        return await self._navrhni("uprav", {"osoba": self._osoba, **self._clenstvo(udaje, c)},
                                   lambda e: self._formular("upravit", self._polia_clena(c), e, meno=c["meno"]))

    async def async_step_pozastavit(self, udaje=None):
        return await self._navrhni("pozastav", {"osoba": self._osoba})

    async def async_step_vratit(self, udaje=None):
        return await self._navrhni("vrat", {"osoba": self._osoba})

    async def async_step_odobrat(self, udaje=None):
        return await self._navrhni("odober", {"osoba": self._osoba})

    async def async_step_odovzdat(self, udaje=None):
        return await self._navrhni("odovzdaj", {"osoba": self._osoba})

    async def async_step_zmenit_ucet(self, udaje=None):
        if (c := self._clen()) is None:
            return self._koniec(UZ_NIE_JE)
        novi = {s.attributes["user_id"]: s.name for s in self._novi().values() if s.attributes.get("user_id")}
        if not novi:
            return self._koniec("V Home Assistante nie je žiadny ďalší účet. Najprv ho založte v časti Nastavenia, Ľudia.")
        if udaje is not None:
            return await self._navrhni("ucet", {"osoba": self._osoba, "ucet": udaje["ucet"]})
        return self._formular("zmenit_ucet", {probatio.Required("ucet"): _vyber(novi)}, meno=c["meno"])

    async def async_step_zabudnut_telefon(self, udaje=None):
        return await self._navrhni("telefony", {"osoba": self._osoba, "telefony": []})

    async def async_step_telefon(self, udaje=None):
        """Vlastné telefóny. Pridať ďalší sa dá len potvrdením na tom, ktorý už dom pozná."""
        if veta := self._prekazka():
            return self._koniec(veta)
        ja, zaznamy = self._ja(), (self.hass.data.get("mobile_app") or {}).get("config_entries") or {}
        moje = {cislo: zaznamy[w].data.get("device_name") or "telefón bez mena"
                for w, cislo in self._clenovia._zariadenia(ja["ucet"]).items()}
        if not moje:
            return self._koniec("Na žiadnom telefóne nie ste prihlásený do aplikácie Home Assistant.")
        if udaje is not None:
            return await self._navrhni("telefony", {"osoba": ja["osoba"], "telefony": udaje["telefony"]})
        return self._formular("telefon", {probatio.Required(
            "telefony", default=[t for t in ja["telefony"] if t in moje]): _vyber(moje, viac=True)})

    # --- domáca skupina -----------------------------------------------------------------------------------------------

    async def async_step_skupina(self, udaje=None):
        if veta := self._prekazka():
            return self._koniec(veta)
        s = self._clenovia.snimka
        moznosti = ["vydat_kod", "zdielanie", "odist"] if s["skupina"]["clen"] else ["zalozit", "zadat_kod"]
        moznosti += ["cakaju"] if s["cakaju"] else []
        try:
            vety = (await self._clenovia.zavolaj("skupina"))["vety"]
        except zi.Odmietnutie as e:
            return self._koniec(str(e))
        return self.async_show_menu(step_id="skupina", menu_options=moznosti,
                                    description_placeholders={"stav": "\n\n".join(vety)})

    async def async_step_zalozit(self, udaje=None):
        return await self._navrhni("skupina", {"co": "zaloz"})

    async def async_step_odist(self, udaje=None):
        return await self._navrhni("skupina", {"co": "odid"})

    async def async_step_vydat_kod(self, udaje=None):
        if veta := self._prekazka():
            return self._koniec(veta)
        try:
            kod = (await self._clenovia.zavolaj("vydaj_kod", kto=self._ja()["osoba"]))["kod"]
        except zi.Odmietnutie as e:
            return self._koniec(str(e))
        return self._koniec(f"Kód pre ďalší dom: {kod}. Platí 10 minút a na jeden raz. V druhom dome ho zadajte na tom istom "
                            "mieste, voľba Zadať kód z iného domu. Sám nič neotvorí, vstup potvrdí správca oboch domov.")

    async def async_step_zadat_kod(self, udaje=None):
        if veta := self._prekazka():
            return self._koniec(veta)
        chyba = None
        if udaje is not None:
            try:
                await self._clenovia.zavolaj("zadaj_kod", kto=self._ja()["osoba"], kod=udaje["kod"])
                return self._koniec("Kód je zadaný. Keď sa druhý dom ozve, príde vám do telefónu žiadosť o vstup do skupiny.")
            except zi.Odmietnutie as e:
                chyba = str(e)
        return self._formular("zadat_kod", {probatio.Required("kod"): str}, chyba)

    async def async_step_zdielanie(self, udaje=None):
        s = self._clenovia.snimka["skupina"]
        if udaje is not None:
            return await self._navrhni("zdielanie", {"vypnute": sorted(set(s["polozky"]) - set(udaje.get("zdielat") or ()))})
        zdielat = [p for p in s["polozky"] if p not in s["vypnute"]]
        return self._formular("zdielanie", {probatio.Optional("zdielat", default=zdielat): _vyber(
            {p: p.replace("_", " ").capitalize() for p in s["polozky"]}, viac=True)})

    async def async_step_cakaju(self, udaje=None):
        """Žiadosť skupiny platí dlhšie než upozornenie, preto sa dá poslať do telefónu znova."""
        if veta := self._prekazka():
            return self._koniec(veta)
        cakaju = {z["id"]: z["veta"] for z in self._clenovia.snimka["cakaju"]}
        if udaje is None:
            return self._formular("cakaju", {probatio.Required("ziadost"): _vyber(cakaju)})
        if udaje["ziadost"] not in cakaju:
            return self._koniec("Táto žiadosť už neplatí.")
        try:
            self._zmena = await self._clenovia.ziadaj(udaje["ziadost"], cakaju[udaje["ziadost"]], [self._ja()["osoba"]])
        except zi.Odmietnutie as e:
            return self._koniec(str(e))
        return await self.async_step_potvrdenie()

    # --- obnovovací kód --------------------------------------------------------------------------------------------------

    async def async_step_kod(self, udaje=None):
        """Kód sa ukáže skôr, než začne platiť: kým ho človek neodpíše a nepotvrdí v telefóne, platí starý papierový."""
        if veta := self._prekazka():
            return self._koniec(veta)
        if not (self._ja()["zakladatel"] or self._ja()["ponuka"]):
            return self._koniec("Obnovovací kód mení len zakladateľ domácnosti.")
        if self._kod is None:
            try:
                self._kod = await self._clenovia.zavolaj("kod")
            except zi.Odmietnutie as e:
                return self._koniec(str(e))
        polia = {probatio.Required("koniec"): str}
        if udaje is None:
            return self._formular("kod", polia, kod=self._kod["kod"])
        return await self._navrhni("kod", {"cislo": self._kod["cislo"], "koniec": udaje["koniec"]},
                                   lambda e: self._formular("kod", polia, e, kod=self._kod["kod"]))
