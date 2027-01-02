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

let pasmo;
const formaty = new Map();
export function nastavPasmo(nove) {
  try { pasmo = nove ? new Intl.DateTimeFormat("sk-SK", {timeZone: nove}).resolvedOptions().timeZone : undefined; }
  catch { pasmo = undefined; }
  formaty.clear();
}
function tvar(volby, jazyk = "sk-SK") {
  const kluc = jazyk + JSON.stringify(volby);
  if (!formaty.has(kluc)) formaty.set(kluc, new Intl.DateTimeFormat(jazyk, {timeZone: pasmo, ...volby}));
  return formaty.get(kluc);
}
export const hodiny = d => tvar({hour: "numeric", minute: "2-digit"}).format(typeof d === "string" ? new Date(d) : d);
export const denSlovom = d => tvar({weekday: "long", day: "numeric", month: "long"}).format(d);
export const datum = d => tvar({year: "numeric", month: "2-digit", day: "2-digit"}, "sv-SE").format(typeof d === "string" ? new Date(d) : d);
export const denTyzdna = d => tvar({weekday: "long"}).format(d);
// Čas merania, ktoré prestalo chodiť. Bez neho by včerajšia teplota vyzerala ako dnešná.
export const merane = (kedy, teraz) => !kedy ? "" : datum(new Date(kedy)) === datum(teraz) ? "merané o " + hodiny(new Date(kedy)) : "merané " + (datum(new Date(kedy)) === datum(new Date(+teraz - 864e5)) ? "včera" : tvar({day: "numeric", month: "numeric"}).format(new Date(kedy)));
export const hodina = d => +tvar({hour: "2-digit", hourCycle: "h23"}).format(d);

export function mena(zoznamMien) {
  return zoznamMien.length < 2 ? zoznamMien.join("") : zoznamMien.slice(0, -1).join(", ") + " a " + zoznamMien[zoznamMien.length - 1];
}
