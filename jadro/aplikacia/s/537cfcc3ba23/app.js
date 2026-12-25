// Redimo Domov: jedna aplikácia, dve podoby. Tablet na stene a telefón majú rovnaké údaje, panely aj práva.
import {h, ikona, text, znak, skry, hodina, hodiny, vymenIkonu} from "./zaklad.js";
import {dom, pocuvaj, oznam, zacni, strazSpojenie, teraz} from "./spojenie.js";
import {pripojPanely, zavri, jeOtvoreny, otvor} from "./panely.js";
import {stena} from "./stena.js";
import {telefon} from "./telefon.js";
import "./rozhovor.js";
import "./budik.js";
import {hlasObal, forma, pozvanka} from "./zariadenie.js";
import {odomknute, odpocet} from "./tablet.js";
import {kameraJeOtvorena, zavriKameru} from "./kamery.js";

const koren = document.getElementById("app"), html = document.documentElement;
const VECER = 22, RANO = 6, POKOJ = 45000;  // v noci ostanú po chvíli pokoja len čas, teplota a to, čo je dôležité
let pohlad = null, dotyk = Date.now(), zamok = null;

const jeTam = () => !!pohlad && pohlad.el.isConnected;  // pozvánka alebo odhlásenie mohli obrazovku medzitým nahradiť
function postav() {
  const nova = forma();
  if (html.dataset.forma === nova && jeTam()) return;
  html.dataset.forma = nova;
  if (!dom.popis) { pohlad = null; return; }  // otočenie telefónu nesmie zakryť pozvánku, dom sa postaví, až keď príde
  const stary = pohlad?.el;
  pohlad = nova === "stena" ? stena() : telefon();
  if (stary?.isConnected) stary.replaceWith(pohlad.el); else koren.replaceChildren(pohlad.el);
  obnov();
  drzObrazovku();
}

// Poplach má prednosť pred všetkým. Potvrdený sa znova ukáže, až keď sa zmení.
const poplachText = h("p"), poplachIkona = ikona("pozor"), potvrdene = new Set();
const poplach = h("dialog.poplach", {"aria-labelledby": "poplach-text"}, poplachIkona, poplachText,
  h("div.rad", {}, h("button.tl", {type: "button", onclick: () => { poplach.close(); otvor("pozor"); }}, "Podrobnosti"),
    h("button.tl.hlavne", {type: "button", onclick: () => poplach.close()}, "Rozumiem")));
poplachText.id = "poplach-text";
poplach.addEventListener("close", () => { if (poplach.dataset.kluc) potvrdene.add(poplach.dataset.kluc); });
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
  if (!o || poplach.open) { if (osoba.open) osoba.close(); return; }
  if (o.kedy === videna || osoba.open && osoba.dataset.kedy === o.kedy) return;
  osoba.dataset.kedy = o.kedy;
  text(obrazText, "Niekto je " + o.kde + ", " + hodiny(o.kedy) + ".");
  kamera.href = o.stranka;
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
  noc();
  vydanie();
}

let podsvietenie = "";
function noc() {
  const n = hodina(teraz()), tma = html.dataset.forma === "stena" && (n >= VECER || n < RANO), dolezite = poplach.open || osoba.open;
  const pokoj = Date.now() - dotyk > POKOJ && !jeOtvoreny() && !kameraJeOtvorena() && !dolezite;
  znak(html, "data-noc", tma && pokoj ? "" : null);
  // V obale tabletu sa stlmí aj podsvietenie. V noci pri človeku svieti len mierne, poplach a človek pri dverách naplno.
  const nove = !tma || dolezite ? "naplno" : pokoj ? "noc" : "mierne";
  if (nove !== podsvietenie) { podsvietenie = nove; globalThis.Obal?.noc(nove !== "naplno", nove === "mierne"); }
}
// Obal zbadal pri obrazovke pohyb. Obraz z kamery neopustil tablet, sem prišla len správa, že tam niekto je.
addEventListener("app-pohyb", () => { dotyk = Date.now(); noc(); });
// Tlačidlo Späť v obale zavrie najprv to, čo je otvorené navrchu. V prehliadači to robí sám prehliadač.
addEventListener("app-naspat", u => {
  const navrchu = document.activeElement?.closest?.("dialog[open]") || [...document.querySelectorAll("dialog[open]")].pop();
  if (navrchu) { u.preventDefault(); navrchu.close(); }
});

async function drzObrazovku() {
  if (html.dataset.forma !== "stena" || document.hidden || !("wakeLock" in navigator) || zamok && !zamok.released) return;
  try { zamok = await navigator.wakeLock.request("screen"); } catch { /* šetrenie batérie to môže odmietnuť, skúsi sa pri ďalšom dotyku */ }
}

setInterval(() => { if (odomknute()) { const t = odpocet(), el = document.querySelector(".znacka[data-co=zamkni] b"); if (el && t) text(el, t); } }, 1000);

// Obsah sa každú minútu posunie o pár bodov, aby sa stojaci obraz nevpálil do displeja.
function posun() {
  const m = Math.floor(Date.now() / 60000), dx = [0, 2, 3, 2, 0, -2, -3, -2][m % 8], dy = [0, 1, 2, 3, 2, 1, 0, -1][Math.floor(m / 8) % 8];
  html.style.setProperty("--posun-x", dx + "px");
  html.style.setProperty("--posun-y", dy + "px");
}

addEventListener("pointerdown", () => { const spala = html.hasAttribute("data-noc"); dotyk = Date.now(); noc(); drzObrazovku(); if (spala) zobudena = Date.now(); }, true);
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

// Nové vydanie si obrazovka vezme sama, keď ju práve nikto nepoužíva. Pri tom istom vydaní najviac raz, aby sa neobnovovala dokola.
const MOJE = new URL(import.meta.url).pathname.split("/")[3];
let zvonenie = 0;
// Nikto sa obrazovky nedotýka, nič dôležité na nej nie je a nezvoní ani o chvíľu nezazvoní budík.
function pokoj(ako) {
  const kedy = +new Date(dom.stena?.budik?.kedy || 0), ted = +teraz();
  if (kedy && (!zvonenie || kedy < zvonenie || ted > zvonenie + 27e5)) zvonenie = kedy;
  return !(jeOtvoreny() || kameraJeOtvorena() || poplach.open || osoba.open || Date.now() - dotyk < ako || zvonenie && ted > zvonenie - 9e5 && ted < zvonenie + 27e5);
}
function vydanie() {
  hlasObal(pokoj(120000));
  const nove = dom.ide && dom.popis?.verzia;
  if (!nove || nove === MOJE || !pokoj(20000)) return;
  try {
    if (sessionStorage.getItem("app-vydanie") === nove) return;
    sessionStorage.setItem("app-vydanie", nove);
  } catch { return; }
  location.reload();
}
// Podrobná správa žije na stránkach portálu. Odkiaľ človek prišiel, si pamätá prehliadač, aby sa vedel vrátiť.
document.addEventListener("click", u => {
  if (u.target.closest?.("a[href^='/']")) try { sessionStorage.setItem("app-spat", html.dataset.forma); } catch { /* vráti sa ručne */ }
});
try { sessionStorage.removeItem("app-spat"); } catch { /* nebolo sa odkiaľ vracať */ }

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
