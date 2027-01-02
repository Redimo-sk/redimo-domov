"""Súkromný formulár učenia. Vety sa vracajú len spojeniu správcu, ktorý sa na ne pýtal."""
import asyncio
import itertools

import probatio
from aiohttp import web
from homeassistant.components import frontend, websocket_api
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import callback
from homeassistant.helpers.start import async_at_started

CESTA = "/redimo_domov/ucenie.js"


class Karta(HomeAssistantView):
    url = CESTA
    name = "redimo_domov:ucenie"
    requires_auth = False                    # len statický program bez údajov domácnosti

    async def get(self, request):
        return web.Response(text=PROGRAM, content_type="application/javascript")


class Ucenie:
    def __init__(self):
        self.spojenie = None
        self.cisla = itertools.count(1)
        self.caka = {}

    def odpoj(self, spojenie):
        if self.spojenie and self.spojenie[0] is spojenie:
            self.spojenie = None

    async def vybav(self, hass, spojenie, sprava):
        ucet = spojenie.user
        if not ucet.is_admin or not ucet.is_active or ucet.system_generated:
            spojenie.send_error(sprava["id"], "unauthorized", "Učiť dom môže len správca.")
            return
        if not self.spojenie or len(self.caka) >= 16:
            spojenie.send_error(sprava["id"], "unavailable", "Učenie sa neozýva. Skúste to o chvíľu.")
            return
        mozog, odber = self.spojenie
        cislo = next(self.cisla)
        odpoved = asyncio.get_running_loop().create_future()
        self.caka[cislo] = mozog, odpoved
        try:
            mozog.send_message(websocket_api.event_message(odber, {
                "cislo": cislo, "kto": ucet.id, "volba": sprava.get("volba")}))
            vysledok = await asyncio.wait_for(odpoved, 55)
            if ucet.is_active and ucet.is_admin:
                spojenie.send_result(sprava["id"], vysledok)
        except TimeoutError:
            spojenie.send_error(sprava["id"], "timeout", "Skontrolujte návrhy a obnovte zoznam.")
        finally:
            self.caka.pop(cislo, None)

    def odpovedz(self, spojenie, cislo, vysledok):
        if cislo in self.caka:
            kto, odpoved = self.caka[cislo]
            if kto is spojenie and not odpoved.done():
                odpoved.set_result(vysledok)


def priprav(hass, domov):
    ucenie = Ucenie()

    @websocket_api.require_admin
    @websocket_api.websocket_command({probatio.Required("type"): "redimo_domov/ucenie",
                                      probatio.Optional("volba"): {probatio.Required("veta"): int,
                                                                  probatio.Required("vyznam"): str}})
    @websocket_api.async_response
    async def formular(hass, connection, msg):
        await ucenie.vybav(hass, connection, msg)

    @websocket_api.require_admin
    @websocket_api.websocket_command({probatio.Required("type"): "redimo_domov/ucenie_sluzba",
                                      probatio.Optional("cislo"): int, probatio.Optional("vysledok"): dict})
    @callback
    def sluzba(hass, connection, msg):
        if domov.clenovia and domov.clenovia._mozog[0] not in (None, connection.user.id):
            connection.send_error(msg["id"], "unauthorized", "Pripojiť sa môže len služba učenia.")
            return
        if "cislo" in msg:
            ucenie.odpovedz(connection, msg["cislo"], msg.get("vysledok", {}))
        else:
            ucenie.spojenie = connection, msg["id"]
            connection.subscriptions[msg["id"]] = lambda: ucenie.odpoj(connection)
        connection.send_result(msg["id"])

    websocket_api.async_register_command(hass, formular)
    websocket_api.async_register_command(hass, sluzba)
    hass.http.register_view(Karta())
    @callback
    def pridaj_kartu(hass):
        frontend.add_extra_js_url(hass, CESTA)

    async_at_started(hass, pridaj_kartu)


PROGRAM = """
if (!customElements.get("redimo-ucenie")) {
  customElements.define("redimo-ucenie", class extends HTMLElement {
    setConfig() {}
    set hass(ha) {
      if (this.ucet === ha.user?.id) return;
      this.ucet = ha.user?.id;
      this.replaceChildren();
      if (!ha.user?.is_admin) return;
      const karta = document.createElement("ha-card");
      karta.style.padding = "16px";
      this.append(karta);
      const pridaj = (typ, text) => {
        const prvok = document.createElement(typ);
        prvok.textContent = text;
        prvok.style.cssText = "display:block;width:100%;margin:8px 0;min-height:40px;font:inherit";
        karta.append(prvok);
        return prvok;
      };
      const obnov = async (volba) => {
        karta.replaceChildren();
        pridaj("p", "Čakám na odpoveď domu…");
        try {
          const data = await ha.callWS({type:"redimo_domov/ucenie", ...(volba ? {volba} : {})});
          karta.replaceChildren();
          if (data.sprava) pridaj("p", data.sprava);
          if (data.vety?.length) {
            const veta = pridaj("select", "");
            veta.setAttribute("aria-label", "Veta");
            for (const v of data.vety) veta.add(new Option(v.text + " · " + v.izba + " " + v.kedy + " (" + v.pocet + "×)", v.cislo));
            const vyznam = pridaj("select", "");
            vyznam.setAttribute("aria-label", "Význam");
            vyznam.add(new Option("Vyberte význam alebo Zahodiť", ""));
            for (const v of data.vyznamy) vyznam.add(new Option(v.nazov, v.id));
            const potvrd = pridaj("button", "Potvrdiť výber");
            potvrd.disabled = true;
            vyznam.onchange = () => { potvrd.disabled = !vyznam.value; };
            veta.onchange = () => { vyznam.selectedIndex = 0; potvrd.disabled = true; };
            potvrd.onclick = () => obnov({veta:Number(veta.value), vyznam:vyznam.value});
            if (!data.pripravene) pridaj("p", "Na učenie treba pripraviť návrhy príkazom bin/domov sprav 10-agenti.");
          } else if (data.vety) pridaj("p", "Zatiaľ nemám ďalšie vety.");
        } catch (e) {
          karta.replaceChildren();
          pridaj("p", e.message || "Učenie sa neozýva.");
        }
        pridaj("button", "Obnoviť zoznam").onclick = () => obnov();
      };
      obnov();
    }
  });
}
"""
