// Spoločný tablet nie je človek. Ukazuje a ovláda dom, osobné veci mu na chvíľu odomkne PIN dospelého. Čo smie, rozhoduje vždy server.
import {h, ikona, text, skry} from "./zaklad.js";
import {dom, tablet, nacitaj, naParovanie} from "./spojenie.js";
import {OBSAH, povedz, zavri} from "./panely.js";
import {zavriKameru} from "./kamery.js";

const DOTYK_S = 30;  // dotyk predĺži odomknutie najviac raz za toľko sekúnd
export const jeTablet = () => !!dom.popis?.spolocny?.tablet;
export const odomknute = () => dom.popis?.spolocny?.povysenie || null;
export const daSaOdomknut = () => jeTablet() && !!dom.popis.spolocny.s_pin?.length;

// ------------------------------------------------------------ PIN
OBSAH.pin = () => {
  const ludia = dom.popis.spolocny.s_pin, veta = h("p.p-veta", {}, "Kto ste?"), mena = h("div.t-mena"), chyba = h("p.r-chyba", {role: "alert"});
  const bodky = h("p.t-bodky", {role: "status"}), klavesy = h("div.t-klavesy", {role: "group", "aria-label": "Číselník"}), cast = h("div.t-pin", {hidden: true}, bodky, chyba, klavesy);
  let osoba = null, pin = "", ide = false;

  const ukaz = () => {
    bodky.replaceChildren(h("span.vidno-citacke", {}, pin.length ? "Zadané číslice: " + pin.length : "Zatiaľ nič nezadané"), ...Array.from({length: Math.max(4, pin.length)}, (_, i) => h("i", {data: {plna: i < pin.length ? "" : null}})));
    hotovo.disabled = pin.length < 4 || ide;
  };
  const pridaj = c => { if (ide || pin.length >= 8) return; pin += c; text(chyba, ""); ukaz(); };
  const uber = () => { if (ide) return; pin = pin.slice(0, -1); ukaz(); };
  async function odosli() {
    if (ide || pin.length < 4) return;
    ide = true; ukaz();
    const o = await tablet("/app/pin", {osoba: osoba.osoba, pin});
    ide = false; pin = "";
    if (!o.ok) { text(chyba, o.chyba || "PIN nesedí."); return ukaz(); }
    await nacitaj().catch(() => {});
    zavri();
    povedz("Odomknuté. Zamkne sa to samo.");
  }
  function vyber(o) {
    osoba = o;
    text(veta, o.meno + ", zadajte PIN.");
    skry(mena, true); skry(cast, false);
    ukaz();
    klavesy.querySelector("button")?.focus({preventScroll: true});
  }
  const klaves = (obsah, akcia, popis, trieda = "") => h("button.t-klaves" + trieda, {type: "button", "aria-label": popis, onclick: akcia}, obsah);
  const hotovo = klaves(ikona("fajka"), odosli, "Potvrdiť", ".hlavne");
  klavesy.append(...[..."123456789"].map(c => klaves(c, () => pridaj(c), c)), klaves(ikona("spat"), uber, "Vymazať poslednú číslicu"), klaves("0", () => pridaj("0"), "0"), hotovo);
  cast.addEventListener("keydown", u => { if (/^[0-9]$/.test(u.key)) pridaj(u.key); else if (u.key === "Backspace") uber(); });
  mena.append(...ludia.map(o => h("button.tl", {type: "button", onclick: () => vyber(o)}, ikona("ucet"), o.meno)));
  return {nadpis: "Odomknúť", obrazok: "zamok", necinnost: 30000, deti: [veta, mena, cast, h("p.poznamka", {}, "PIN si každý nastaví na svojom telefóne v časti Účet. Tablet sa po chvíli zamkne sám.")], potom: () => { if (ludia.length === 1) vyber(ludia[0]); }};
};

export async function zamkni() {
  const o = await tablet("/app/zamkni");
  if (!o.ok) povedz(o.chyba, true);
  zavri();
  zavriKameru();
  await nacitaj().catch(() => {});
}

// Odomknutie trvá od posledného dotyku. Server o dotyku nevie, preto mu ho stena povie, a po skončení si vypýta, čo smie teraz.
let povedane = 0;
addEventListener("pointerdown", async () => {
  if (!odomknute() || Date.now() - povedane < DOTYK_S * 1000) return;
  povedane = Date.now();
  const o = await tablet("/app/dotyk");
  if (o.povysenie) dom.zamkneSa = Date.now() + o.povysenie.sekund * 1000; else if (o.ok) nacitaj().catch(() => {});
}, true);

let pytaneO = 0;
export function odpocet() {
  if (!odomknute()) return "";
  const s = Math.max(0, Math.round((dom.zamkneSa - Date.now()) / 1000));
  if (!s && Date.now() - pytaneO > 3000) { pytaneO = Date.now(); zavri(); zavriKameru(); nacitaj().catch(() => {}); }
  return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
}

// ------------------------------------------------------------ prvé spustenie
// Tablet pridá správca zo svojho telefónu. V obale si tablet QR kód prečíta prednou kamerou sám, v prehliadači ho treba odfotiť fotoaparátom.
function parovanie() {
  const OBAL = globalThis.Obal, vie = !!OBAL?.skenuj;
  const kroky = ["V telefóne otvorte Redimo Domov, časť Členovia, a ťuknite na Pridať tablet.",
    vie ? "Ukáže sa QR kód. Ťuknite tu na Prečítať kód a podržte telefón pred tabletom." : "Ukáže sa QR kód. Odfoťte ho fotoaparátom tohto tabletu a otvorte odkaz.",
    "Potvrďte Urobiť z neho spoločný tablet."];
  return h("main.parovanie", {}, h("h1", {}, "Pridajte tento tablet k domovu"), h("ol.t-kroky", {}, kroky.map(k => h("li", {}, k))),
    h("div.rad", {}, vie && h("button.tl.hlavne", {type: "button", onclick: () => OBAL.skenuj()}, "Prečítať kód"), h("a.tl", {href: "/prihlasenie"}, "Prihlásiť sa inak")));
}
naParovanie.f = () => {
  if (naParovanie.ide) return;
  naParovanie.ide = true;
  zavri();
  document.documentElement.dataset.forma = "stena";
  document.getElementById("app").replaceChildren(parovanie());
};
