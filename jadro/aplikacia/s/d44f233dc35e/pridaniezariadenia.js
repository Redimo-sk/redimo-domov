// Pridanie tohto zariadenia k domácnosti a obrazovka po odhlásení. Platí pre server, ktorý prihlasuje kľúčom, portál má vlastné stránky.
import {h, text} from "./zaklad.js";
import {brana, zacni, zastav, zatvor, zabudni, naOdhlasene} from "./spojenie.js";
import {vezmiPozvanku, pridaj as pridajKluc, prihlasNove, cakaPrihlasenie} from "./kluc.js";
import {povedz} from "./panely.js";

const OBAL = globalThis.Obal, maKameru = () => { try { return !!OBAL.skenuj && !!JSON.parse(OBAL.stav()).kamera; } catch { return false; } };

export function forma() {
  let volba = "auto";
  try { volba = localStorage.getItem("app-forma") || "auto"; } catch { /* bez úložiska rozhodne veľkosť */ }
  const adresa = new URLSearchParams(location.search).get("forma");
  if (["stena", "telefon"].includes(adresa)) return adresa;
  return volba !== "auto" ? volba : Math.min(innerWidth, innerHeight) >= 560 ? "stena" : "telefon";
}

function cela(...deti) {
  document.querySelectorAll("dialog[open]").forEach(d => d.close());
  document.documentElement.dataset.forma = forma();
  document.getElementById("app").replaceChildren(...deti);
}
// Malý riadok s pôvodom programu. Server ho berie z jadro/povod.json a dá ho aj bez prihlásenia, nič o domácnosti v ňom nie je.
let povod = null;
function riadokPovodu() {
  const el = h("small.poznamka");
  if (!povod) povod = fetch("/app/povod.json", {redirect: "error", cache: "no-store", headers: {Accept: "application/json"}})
    .then(o => o.ok ? o.json() : {}).catch(() => ({}));
  povod.then(p => { if (!p?.podpis) povod = null; text(el, typeof p?.podpis === "string" ? p.podpis : ""); });
  return el;
}
const pridanie = (...deti) => h("main.pridanie", {}, ...deti, riadokPovodu());
naOdhlasene.f = () => cela(pridanie(h("h1", {}, "Toto zariadenie je odhlásené."), h("p", {}, "Požiadajte správcu domácnosti o novú pozvánku."),
  maKameru() && h("div.rad", {}, h("button.tl.hlavne", {type: "button", onclick: () => OBAL.skenuj()}, "Prečítať kód"))));

function dalej() {
  cela(h("p.otvaram", {role: "status"}, "Otváram domov…"));
  zacni();
}

async function prihlasZariadenie() {
  zastav();
  zatvor();
  zabudni();
  cela(h("p.otvaram", {role: "status"}, "Prihlasujem zariadenie…"));
  const uspech = await prihlasNove().catch(() => false);
  if (brana.zamknute) {
    brana.poOdomknuti = prihlasZariadenie;
    return;
  }
  if (uspech) return dalej();
  cela(pridanie(h("p", {role: "alert"}, "Prihlásenie sa nepodarilo. Skúste to, prosím, znova."),
    h("button.tl.hlavne", {type: "button", onclick: prihlasZariadenie}, "Skúsiť znova")));
}

/* Pozvánka z adresy. True, keď sa aplikácia najprv pýta človeka a dom sa zatiaľ nenačíta. */
export function pozvanka() {
  const p = vezmiPozvanku();
  if (!p && cakaPrihlasenie()) { prihlasZariadenie(); return true; }
  if (p === null) return false;
  if (!p) { povedz("Táto pozvánka nie je úplná. Požiadajte, prosím, správcu domácnosti o novú.", true); return false; }
  zastav();
  const meno = forma() === "stena" ? "Tablet" : "Telefón", chyba = h("p.r-chyba", {role: "alert"});
  const pole = h("input.n-pole", {type: "text", value: meno, maxlength: 60, autocomplete: "off", enterkeyhint: "done"}), pridat = h("button.tl.hlavne", {}, "Pridať");
  const nie = h("button.tl", {type: "button", onclick: () => cakaPrihlasenie() ? prihlasZariadenie() : dalej()}, "Teraz nie");
  cela(pridanie(h("h1", {}, "Pridať toto zariadenie k domácnosti?"), h("form", {onsubmit: async u => {
    u.preventDefault();
    if (pridat.disabled) return;
    pridat.disabled = nie.disabled = true;
    text(chyba, "");
    const o = await pridajKluc(p, pole.value.trim() || meno);
    if (o.ok) return prihlasZariadenie();
    text(chyba, o.sprava);
    pridat.disabled = nie.disabled = false;
  }}, h("label", {}, "Ako sa má volať", pole), chyba, h("div.rad", {}, pridat, nie))));
  return true;
}
