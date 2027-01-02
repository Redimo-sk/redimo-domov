// Redimo Domov: jedna aplikácia, dve podoby. Tablet na stene a telefón majú rovnaké údaje, panely aj práva.
import {h, ikona, text, znak, skry, hodina, hodiny, vymenIkonu} from "./zaklad.js";
import {dom, pocuvaj, oznam, zacni, strazSpojenie, teraz, brana} from "./spojenie.js";
import "./zamok.js";
import {NECINNOST, pripojPanely, zavri, jeOtvoreny, otvor, povedz} from "./panely.js";
import {stena} from "./stena.js";
import {telefon} from "./telefon.js";
import "./rozhovor.js";
import "./budik.js";
import "./kartasvetla.js";
import "./dalsiemoznosti.js";
import "./kdesme.js";
import {hlasObal} from "./zariadenie.js";
import {forma, pozvanka} from "./pridaniezariadenia.js";
import {odomknute, odpocet} from "./tablet.js";
import {kameraJeOtvorena, zavriKameru} from "./kamery.js";

const koren = document.getElementById("app"), html = document.documentElement;
const snimanie = h("small.s-snimanie", {hidden: true}, "Predná kamera zisťuje pohyb, nič neukladá. Vypne ju správca.");
document.body.append(snimanie);
const kameraBezi = () => skry(snimanie, !globalThis.Obal?.snima?.());
addEventListener("app-obal", kameraBezi);
kameraBezi();
if (globalThis.Obal?.snima) setInterval(kameraBezi, 500);
const VECER = 22, RANO = 6, POKOJ = 45000;  // v noci sa po chvíli pokoja len stlmí jas, dizajn ostáva rovnaký a prvý dotyk obrazovku iba rozsvieti
const NAPLNO = 60000;  // toľko po dotyku svieti tablet na stene naplno, inak je stále rozsvietený miernejšie
let pohlad = null, dotyk = Date.now(), tuk = 0, zamok = null;

const jeTam = () => !!pohlad && pohlad.el.isConnected;  // pozvánka alebo odhlásenie mohli obrazovku medzitým nahradiť
function postav() {
  const nova = forma();
  if (html.dataset.forma === nova && jeTam()) return;
  html.dataset.forma = nova;
  if (!dom.popis) { pohlad = null; return; }  // otočenie telefónu nesmie zakryť pozvánku, dom sa postaví, až keď príde
  pohlad?.koniec?.();
  const stary = pohlad?.el;
  pohlad = nova === "stena" ? stena() : telefon();
  if (stary?.isConnected) stary.replaceWith(pohlad.el); else koren.replaceChildren(pohlad.el);
  obnov();
  drzObrazovku();
}

// Poplach má prednosť pred všetkým. Potvrdený sa znova ukáže, až keď sa zmení.
const poplachText = h("p"), poplachIkona = ikona("pozor"), potvrdene = new Set();
const poplach = h("dialog.poplach", {"aria-labelledby": "poplach-text"}, poplachIkona, poplachText,
  h("div.rad", {}, h("button.tl", {type: "button", onclick: () => { rozumiem(); if (dom.popis) otvor("pozor"); }}, "Podrobnosti"),
    h("button.tl.hlavne", {type: "button", onclick: rozumiem}, "Rozumiem")));
poplachText.id = "poplach-text";
// Potvrdí ho len človek: tlačidlom alebo návratom späť. Keď okno zavrie aplikácia, poplach potvrdený nie je.
function rozumiem() {
  if (poplach.dataset.kluc) potvrdene.add(poplach.dataset.kluc);
  poplach.close();
}
poplach.addEventListener("cancel", u => { u.preventDefault(); rozumiem(); });
function stavPoplachu() {
  const kriticke = (dom.stena.pozor || []).filter(u => u.kriticke), kluc = kriticke.map(u => u.id + u.text).join("|");
  if (!kluc) { potvrdene.clear(); if (poplach.open) poplach.close(); return; }
  if (potvrdene.has(kluc) || poplach.open && poplach.dataset.kluc === kluc) return;
  poplach.dataset.kluc = kluc;
  vymenIkonu(poplachIkona, kriticke[0].ikona || "pozor");
  text(poplachText, kriticke.map(u => u.text).join(" "));
  zavri();
  if (!poplach.open) poplach.showModal();
}

// Niekto cudzí pri vchode: obraz z kukátka hneď a cez celú obrazovku. Rodinu dom pri odchode a príchode sám vynechá.
const obraz = h("img", {alt: "Obraz z kamery pri vchode", decoding: "async"}), obrazText = h("p"), kamera = h("a.tl", {}, "Kamera a záznamy");
const osoba = h("dialog.navsteva", {"aria-labelledby": "osoba-text"}, h("div.ob-ram", {}, h("p.ob-caka", {}, "Obraz sa načítava…"), obraz), h("div.ob-pata", {}, obrazText,
  h("div.rad", {}, kamera, h("button.tl.hlavne", {type: "button", onclick: () => osoba.close()}, "Zavrieť"))));
obrazText.id = "osoba-text";
let videna = "", obnovaObrazu = 0;
obraz.addEventListener("load", () => { obraz.hidden = false; });
obraz.addEventListener("error", () => { obraz.hidden = true; });
osoba.addEventListener("close", () => { videna = osoba.dataset.kedy || ""; clearInterval(obnovaObrazu); obraz.removeAttribute("src"); });
function stavOsoby() {
  const o = dom.ide && dom.stena.osoba;
  if (!o?.obraz || !dom.popis?.kamery || !Number.isFinite(Date.parse(o.kedy)) || +teraz() - Date.parse(o.kedy) >= 90000 || poplach.open) { if (osoba.open) osoba.close(); return; }
  if (o.kedy === videna || osoba.open && osoba.dataset.kedy === o.kedy) return;
  osoba.dataset.kedy = o.kedy;
  text(obrazText, "Niekto je " + o.kde + ", " + hodiny(o.kedy) + ".");
  skry(kamera, !o.stranka);
  if (o.stranka) kamera.href = o.stranka;
  const nacitaj = () => { obraz.src = o.obraz + "?t=" + Date.now(); };
  clearInterval(obnovaObrazu);
  obraz.hidden = true;
  nacitaj();
  // Kamera smie poslať šesťdesiat snímok za minútu všetkým spolu, preto stena obnovuje každé štyri sekundy a telefón ukáže jednu.
  if (html.dataset.forma === "stena") obnovaObrazu = setInterval(nacitaj, 4000);
  zavri();
  if (!osoba.open) osoba.showModal();
}

function obnov() {
  if (!pohlad || !dom.popis) return;
  if (!pohlad.el.isConnected) koren.replaceChildren(pohlad.el);  // po pridaní tabletu sa obrazovka vráti na miesto
  pohlad.obnov();
  if (!dom.popis.kamery) zavriKameru();  // právo sa mohlo skončiť aj inde než na tomto zariadení
  stavPoplachu();
  stavOsoby();
  if (location.hash === "#kdesme" && dom.popis.poloha && !poplach.open && !osoba.open) {
    history.replaceState(null, "", location.pathname + location.search);
    otvor("kdesme");
  }
  noc();
  vydanie();
}

let podsvietenie = "", zmenaJasu = 0;
function noc() {
  const n = hodina(teraz()), tma = html.dataset.forma === "stena" && (n >= VECER || n < RANO), dolezite = poplach.open || osoba.open;
  const pokoj = Date.now() - dotyk >= POKOJ && !jeOtvoreny() && !kameraJeOtvorena() && !dolezite;
  znak(html, "data-noc", tma && pokoj && Date.now() - tuk >= NAPLNO ? "" : null);  // kým svieti naplno, prvý dotyk už platí
  const nove = html.dataset.forma !== "stena" || dolezite || Date.now() - tuk < NAPLNO ? "naplno" : "mierne";
  if (nove !== podsvietenie) { podsvietenie = nove; zmenaJasu = Date.now(); globalThis.Obal?.noc?.(nove !== "naplno", nove === "mierne"); }
}
// Obal zbadal pri obrazovke pohyb. Obraz z kamery neopustil tablet, sem prišla len správa, že tam niekto je.
// Rozsvieti sa naplno na minútu ako po dotyku. Vlastné svetlo obrazovky osvetlí aj miestnosť, tesne po zmene jasu sa preto pohyb neráta, inak by tablet budil sám seba.
addEventListener("app-pohyb", () => {
  if (Date.now() - zmenaJasu < 6000) return;
  dotyk = tuk = Date.now(); noc(); setTimeout(noc, NAPLNO + 100);
});
// Tlačidlo Späť v obale zavrie najprv to, čo je otvorené navrchu. V prehliadači to robí sám prehliadač.
addEventListener("app-naspat", u => {
  const navrchu = document.activeElement?.closest?.("dialog[open]") || [...document.querySelectorAll("dialog[open]")].pop();
  if (navrchu) { u.preventDefault(); if (navrchu === poplach) rozumiem(); else navrchu.close(); }
});

async function drzObrazovku() {
  if (html.dataset.forma !== "stena" || document.hidden || !("wakeLock" in navigator) || zamok && !zamok.released) return;
  try { zamok = await navigator.wakeLock.request("screen"); } catch { /* šetrenie batérie to môže odmietnuť, skúsi sa pri ďalšom dotyku */ }
}

setInterval(() => {
  const pauza = Date.now() - dotyk;
  if (html.dataset.forma === "stena" && pauza >= POKOJ && pauza < POKOJ + 1000) noc();
  if (dom.popis?.spolocny?.tablet && pohlad?.navrat && pokoj(NECINNOST) && !document.querySelector("dialog[open]")) pohlad.navrat();
  if (osoba.open) stavOsoby();
  if (odomknute()) { const t = odpocet(), el = document.querySelector(".znacka[data-co=zamkni] b"); if (el && t) text(el, t); }
}, 1000);

// Aj keď sa v dome nič nemení a nepríde nová udalosť.
setInterval(() => { if (dom.popis?.spolocny?.tablet) hlasObal(false, zobudenie); }, 10000);

// Obsah sa každú minútu posunie o pár bodov, aby sa stojaci obraz nevpálil do displeja.
function posun() {
  const m = Math.floor(Date.now() / 60000), dx = [0, 2, 3, 2, 0, -2, -3, -2][m % 8], dy = [0, 1, 2, 3, 2, 1, 0, -1][Math.floor(m / 8) % 8];
  html.style.setProperty("--posun-x", dx + "px");
  html.style.setProperty("--posun-y", dy + "px");
}

for (const druh of ["input", "keydown"]) addEventListener(druh, () => { dotyk = Date.now(); }, true);
addEventListener("pointerdown", () => { const spala = html.hasAttribute("data-noc"); dotyk = tuk = Date.now(); noc(); setTimeout(noc, NAPLNO + 100); drzObrazovku(); if (spala) zobudena = Date.now(); }, true);
// Nainštalovaná stena si vezme celú obrazovku. Telefónu ostáva horná lišta s hodinami a batériou.
addEventListener("pointerup", () => {
  if (html.dataset.forma === "stena" && !document.fullscreenElement && matchMedia("(display-mode: standalone)").matches) html.requestFullscreen?.({navigationUI: "hide"}).catch(() => { /* ostane s lištou */ });
}, true);
// Prvý dotyk v noci len rozsvieti obrazovku, nesmie omylom nič zapnúť.
let zobudena = 0;
addEventListener("click", u => { if (Date.now() - zobudena < 700) { u.stopPropagation(); u.preventDefault(); } }, true);
addEventListener("resize", () => { if (!/^(INPUT|TEXTAREA)$/.test(document.activeElement?.tagName)) postav(); });  // klávesnica tablet na telefón nezmení
addEventListener("app-forma", postav);
document.addEventListener("visibilitychange", drzObrazovku);

// Verziu určuje skutočne načítaný modul. Obnovenie stránky ešte nie je potvrdenie.
const MOJE = new URL(import.meta.url).pathname.split("/")[3];
let zvonenie = 0;
// Nikto sa obrazovky nedotýka, nič dôležité na nej nie je a nezvoní ani o chvíľu nezazvoní budík.
function pokoj(ako) {
  const kedy = +new Date(dom.stena?.budik?.kedy || 0), ted = +teraz();
  if (kedy && (!zvonenie || kedy < zvonenie || ted > zvonenie + 27e5)) zvonenie = kedy;
  return !(jeOtvoreny() || kameraJeOtvorena() || poplach.open || osoba.open || Date.now() - dotyk < ako || zvonenie && ted > zvonenie - 9e5 && ted < zvonenie + 27e5);
}
// Rovnaká odpoveď nechá ručný prepínač na pokoji aj po obnove stránky.
function zobudenie(chce, zmena = 0) {
  const kluc = "app-zobudenie", volba = zmena ? zmena + ":" + chce : String(chce);
  if (html.dataset.forma !== "stena" || typeof chce !== "boolean" || !globalThis.Obal?.pohyb) return;
  try {
    const stav = JSON.parse(Obal.stav()), posledna = localStorage.getItem(kluc);
    if (!stav.kamera || stav.telefon || posledna === volba) return;
    if (chce || stav.pohyb || zmena || posledna !== null) Obal.pohyb(chce);
    localStorage.setItem(kluc, volba);
  } catch { /* skúsi to znova o chvíľu */ }
}
function vydanie() {
  hlasObal(pokoj(120000), zobudenie);
  const nove = dom.ide && dom.popis?.verzia;
  if (!nove) return;
  const kluc = "app-vydanie-pokus";
  try {
    if (nove === MOJE) {
      if (sessionStorage.getItem(kluc)) sessionStorage.removeItem(kluc);
      return;
    }
    if (!pokoj(20000)) return;
    // Pri pomalej sieti mohol aj po obnove prísť starý obal. Dovolíme jedno opakovanie po minúte.
    const [ciel, kedy, pocet] = (sessionStorage.getItem(kluc) || "").split("|");
    const teraz = Date.now();
    if (ciel === nove && (pocet !== "1" || teraz - Number(kedy) < 60000)) return;
    sessionStorage.setItem(kluc, [nove, teraz, ciel === nove ? 2 : 1].join("|"));
  } catch { return; }
  location.reload();
}
// Podrobná správa žije na stránkach portálu. Odkiaľ človek prišiel, si pamätá prehliadač, aby sa vedel vrátiť.
document.addEventListener("click", u => {
  if (u.target.closest?.("a[href^='/']")) try { sessionStorage.setItem("app-spat", html.dataset.forma); if (u.isTrusted) sessionStorage.setItem("app-dotyk", Date.now()); } catch { /* vráti sa ručne */ }
});
try { sessionStorage.removeItem("app-spat"); sessionStorage.removeItem("app-dotyk"); } catch { /* nebolo sa odkiaľ vracať */ }

// Pri zamknutí sa obrazovka domu zruší celá. Poplach a človek pri dverách sa po odomknutí ukážu znova, tým, že sa zavreli, ich nikto nepotvrdil.
brana.zavri = () => {
  delete poplach.dataset.kluc;
  delete osoba.dataset.kedy;
  if (osoba.open) osoba.close();
  if (poplach.open) poplach.close();
  zavri();
  zavriKameru();
  povedz("");
  pohlad?.koniec?.();
  pohlad = null;
};
globalThis.RedimoBezi = true;  // všetky časti sú načítané, poistka v instaluj.js už netreba
pripojPanely(document.body);
document.body.append(poplach, osoba);
pocuvaj(() => { if (dom.popis && !jeTam()) postav(); else obnov(); });
if (!pozvanka()) zacni();
addEventListener("hashchange", pozvanka);  // pozvánka otvorená v okne, v ktorom už aplikácia beží
strazSpojenie();
posun();
// Tik na začiatku minúty, aby hodiny nemeškali.
(function tik() { obnov(); posun(); setTimeout(tik, Math.min(15000, 60000 - (+teraz() % 60000) + 40)); })();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/app/sw.js", {scope: "/app/"}).catch(() => { /* bez nej chýba len otvorenie bez siete */ });
export {skry, oznam};
