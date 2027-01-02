// Spoločný tablet nie je človek. Ukazuje a ovláda dom, osobné veci mu na chvíľu odomkne PIN dospelého. Čo smie, rozhoduje vždy server.
import {h, ikona, text, skry} from "./zaklad.js";
import {dom, tablet, nacitaj, naParovanie, brana, zatvor, spoj, nastavLehotu, zostava, beh} from "./spojenie.js";
import {OBSAH, povedz, zavri} from "./panely.js";
import {zavriKameru} from "./kamery.js";

const DOTYK_S = 30;  // dotyk predĺži odomknutie najviac raz za toľko sekúnd
export const jeTablet = () => !!dom.popis?.spolocny?.tablet;
export const odomknute = () => dom.popis?.spolocny?.povysenie || null;
export const daSaOdomknut = () => jeTablet() && !!dom.popis.spolocny.s_pin?.length;

// Batériu pozná obal sám, aj keď dom neodpovedá.
export function sledujBateriu(ukaz) {
  if (!globalThis.Obal?.stav) return;
  const citaj = () => {
    let s = null;
    try { s = JSON.parse(Obal.stav()); } catch { /* bez údaja sa nič neukáže */ }
    ukaz(s && !s.telefon ? s.bateria : null);
  };
  citaj();
  addEventListener("app-obal", citaj);
  const casovac = setInterval(citaj, 60000);
  return () => { clearInterval(casovac); removeEventListener("app-obal", citaj); };
}

// ------------------------------------------------------------ PIN
OBSAH.pin = nastavenia => {
  const ludia = dom.popis.spolocny.s_pin, veta = h("p.p-veta", {}, "Kto ste?"), mena = h("div.t-mena"), chyba = h("p.r-chyba", {role: "alert"});
  const bodky = h("p.t-bodky", {role: "status"}), klavesy = h("div.t-klavesy", {role: "group", "aria-label": "Číselník"}), cast = h("div.t-pin", {hidden: true}, bodky, chyba, klavesy);
  let osoba = null, pin = "", ide = false;

  const ukaz = () => {
    bodky.replaceChildren(h("span.vidno-citacke", {}, pin.length ? "Zadané číslice: " + pin.length : "Zatiaľ nič nezadané"), ...Array.from({length: Math.max(6, pin.length)}, (_, i) => h("i", {data: {plna: i < pin.length ? "" : null}})));
    hotovo.disabled = pin.length < 6 || ide;
  };
  const pridaj = c => { if (ide || pin.length >= 8) return; pin += c; text(chyba, ""); ukaz(); };
  const uber = () => { if (ide) return; pin = pin.slice(0, -1); ukaz(); };
  async function odosli() {
    if (ide || pin.length < 6) return;
    ide = true; ukaz();
    if (nastavenia) {
      globalThis.Obal.spravca(nastavenia, osoba.osoba, pin, dom.popis.relacia.csrf);
      pin = "";
      return zavri();
    }
    const o = await tablet("/app/pin", {osoba: osoba.osoba, pin});
    ide = false; pin = "";
    if (!o.ok) { text(chyba, o.chyba || "PIN nesedí."); return ukaz(); }
    try { await nacitaj(); } catch { return text(chyba, "Odomknutie sa nepodarilo overiť. Skúste to znova."); }
    if (!odomknute()) return text(chyba, "Tablet je zamknutý.");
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
  return {nadpis: nastavenia ? "PIN správcu domácnosti" : "Odomknúť", obrazok: "zamok", necinnost: 30000, deti: [veta, mena, cast, h("p.poznamka", {}, "PIN si každý nastaví na svojom telefóne v časti Účet. Tablet sa po chvíli zamkne sám.")], potom: () => { if (ludia.length === 1) vyber(ludia[0]); }};
};

export async function zamkni() {
  const o = await tablet("/app/zamkni");
  if (!o.ok) povedz(o.chyba, true);
  zavri();
  zavriKameru();
  await nacitaj().catch(() => {});
}

// Odomknutie trvá od posledného dotyku. Server o dotyku nevie, preto mu ho stena povie, a po skončení si vypýta, čo smie teraz.
let povedane = 0, dotkolSa = 0, povie = 0;
async function povedzDotyk() {
  povie = 0;
  if (!odomknute() || !(zostava() > 0)) return odpocet();
  const id = odomknute().id, od = beh();
  povedane = Date.now();
  const o = await tablet("/app/dotyk", {kedy: Math.round(dotkolSa + dom.posun)});
  if (odomknute()?.id !== id) return;
  if (o.ok && o.povysenie?.id === id && zostava() > 0) nastavLehotu(o.povysenie, od);
  else if (o.ok) skonci();
}
for (const druh of ["pointerdown", "input"]) addEventListener(druh, u => {
  if (!odomknute() || !u.isTrusted) return;
  if (!(zostava() > 0)) return odpocet();
  dotkolSa = Date.now();
  if (!povie) povie = setTimeout(povedzDotyk, Math.max(0, povedane + DOTYK_S * 1000 - dotkolSa));
}, true);

function skonci(prisielPopis = false) {
  clearTimeout(povie);
  povie = 0;
  brana.zavri?.();
  for (const okno of document.querySelectorAll("dialog[open]:not(.poplach)")) okno.close();
  document.getElementById("app").textContent = "Zamknuté. Čakám na spojenie s domom.";
  if (!prisielPopis) { zatvor(); spoj(); }
}
brana.vyprsanie = server => server ? skonci(true) : odpocet();
document.addEventListener("visibilitychange", odpocet);
addEventListener("pageshow", odpocet);
addEventListener("app-obal", odpocet);
export function odpocet() {
  if (!odomknute()) return "";
  const s = Math.ceil(zostava() / 1000);
  if (!(s > 0)) { skonci(); return ""; }
  return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
}
