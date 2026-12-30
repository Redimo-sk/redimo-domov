// Pomôcky na stavbu obrazovky a slovenské tvary. Bez knižníc a bez štýlov v značkách, tie zakazuje bezpečnostná politika portálu.
const SVG = "http://www.w3.org/2000/svg";

// Android 11 má po výrobnom nastavení prehliadač z roku 2020, kým si ho sám neaktualizuje. Aj v ňom musí obrazovka na stene ísť.
if (globalThis.Element && !Element.prototype.replaceChildren) Element.prototype.replaceChildren = function (...deti) { while (this.lastChild) this.lastChild.remove(); this.append(...deti); };

export function h(znacka, vlastnosti, ...deti) {
  const [tag, ...triedy] = znacka.split(".");
  const el = document.createElement(tag || "div");
  if (triedy.length) el.className = triedy.join(" ");
  for (const [k, v] of Object.entries(vlastnosti || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "data") { for (const [m, x] of Object.entries(v)) if (x != null) el.dataset[m] = x; }
    else if (k in el && typeof v !== "string") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...deti.flat().filter(d => d != null && d !== false));
  return el;
}

export function svg(tag, vlastnosti, ...deti) {
  const el = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(vlastnosti || {})) if (v != null) el.setAttribute(k, v);
  el.append(...deti.filter(Boolean));
  return el;
}

// Server inej domácnosti môže poslať ikonu, ktorú táto kresba nemá. Prázdne miesto by vyzeralo ako chyba.
const kresba = meno => "#i-" + (document.getElementById("i-" + meno) ? meno : "zariadenie");
export function ikona(meno, trieda = "") {
  const pouzi = svg("use", {href: kresba(meno)});
  return svg("svg", {class: "ik " + trieda, viewBox: "0 0 24 24", "aria-hidden": "true"}, pouzi);
}

export function vymenIkonu(el, meno) {
  const pouzi = el.querySelector("use"), href = kresba(meno);
  if (pouzi.getAttribute("href") !== href) pouzi.setAttribute("href", href);
}

// Zapíše len zmenu, aby čítačka obrazovky rovnaký text neopakovala a tablet zbytočne neprekresľoval.
export function text(el, hodnota) {
  const t = hodnota == null ? "" : String(hodnota);
  if (el.textContent !== t) el.textContent = t;
}
export function znak(el, meno, hodnota) {
  const t = hodnota === false || hodnota == null ? null : String(hodnota);
  if (t === null) { if (el.hasAttribute(meno)) el.removeAttribute(meno); }
  else if (el.getAttribute(meno) !== t) el.setAttribute(meno, t);
}
// Stav pre čítačku: aj „nie“ sa musí povedať, chýbajúci znak znamená, že prvok stav vôbec nemá.
export const aria = (el, meno, ano) => znak(el, "aria-" + meno, String(!!ano));
export const skry = (el, ano) => { if (el.hasAttribute("hidden") !== !!ano) el.toggleAttribute("hidden", !!ano); };  // kresba (SVG) vlastnosť hidden nemá

// Prekreslí zoznam len vtedy, keď sa zmenil jeho obsah.
export function zoznam(el, data, riadok) {
  const podpis = JSON.stringify(data);
  if (el.podpis === podpis) return false;
  el.podpis = podpis;
  el.replaceChildren(...data.map(riadok));
  return true;
}

export const cislo = (x, miest = 1) => x == null ? "–" : x.toFixed(miest).replace(".", ",").replace(/^-/, "−");
export const stupne = (x, miest = 1) => x == null ? "–" : cislo(x, miest) + "°";
export const teplota = s => "teplota" in s ? stupne(s.teplota) : "";  // miestnosť bez teplomera nemá ani pomlčku
export const pocet = (n, jeden, dva, pat) => n + " " + (n === 1 ? jeden : n >= 2 && n <= 4 ? dva : pat);
export const velke = t => t ? t[0].toUpperCase() + t.slice(1) : "";

const PASMO = "Europe/Bratislava";
const tvar = volby => new Intl.DateTimeFormat("sk-SK", {timeZone: PASMO, ...volby});
const HODINY = tvar({hour: "numeric", minute: "2-digit"}), DEN = tvar({weekday: "long", day: "numeric", month: "long"}), DEN_TYZDNA = tvar({weekday: "long"}), DEN_MESIAC = tvar({day: "numeric", month: "numeric"});
const DATUM = new Intl.DateTimeFormat("sv-SE", {timeZone: PASMO, year: "numeric", month: "2-digit", day: "2-digit"});
export const hodiny = d => HODINY.format(typeof d === "string" ? new Date(d) : d);
export const denSlovom = d => DEN.format(d);
export const datum = d => DATUM.format(typeof d === "string" ? new Date(d) : d);
export const denTyzdna = d => DEN_TYZDNA.format(d);
// Čas merania, ktoré prestalo chodiť. Bez neho by včerajšia teplota vyzerala ako dnešná.
export const merane = (kedy, teraz) => !kedy ? "" : datum(new Date(kedy)) === datum(teraz) ? "merané o " + hodiny(new Date(kedy)) : "merané " + (datum(new Date(kedy)) === datum(new Date(+teraz - 864e5)) ? "včera" : DEN_MESIAC.format(new Date(kedy)));
export const hodina = d => +tvar({hour: "2-digit", hourCycle: "h23"}).format(d);

export function mena(zoznamMien) {
  return zoznamMien.length < 2 ? zoznamMien.join("") : zoznamMien.slice(0, -1).join(", ") + " a " + zoznamMien[zoznamMien.length - 1];
}
