// Spojenie s domom: celý popis raz, potom len zmeny. Bez spojenia platia posledné údaje aj s časom, z ktorého sú.
import * as kluc from "./kluc.js";

const PAMAT = "app-posledny-stav";
export const dom = {popis: null, podpis: "", zamkneSa: 0, stavy: {}, stena: {}, cas: 0, posun: 0, ide: false, zPamate: false};
const caka = new Map();  // prvok → stav, ktorý človek práve zvolil a dom ho ešte nepotvrdil
const pocuvaci = new Set();
let prud = null, pokus = 0, bezPrudu = 0, planovane = 0, naposledy = 0, ulozene = 0;

export const pocuvaj = f => { pocuvaci.add(f); return () => pocuvaci.delete(f); };
export const oznam = () => pocuvaci.forEach(f => f());
export const teraz = () => new Date(Date.now() + dom.posun);
// Meno, ktoré si domácnosť zvolila. Je vždy v prvom páde, skloňovať ho nevieme.
export const asistentka = () => dom.popis?.asistentka || "Asistentka";
export const prvok = id => dom.popis?.prvky[id];
export const stav = id => ({dostupny: false, zapnuty: false, hodnota: null, ...dom.stavy[id], ...caka.get(id)});

// Koľko sekúnd ostáva do zamknutia tabletu, sa mení stále. Dom sa tým nemení.
const podpisPopisu = p => JSON.stringify({...p, relacia: {...p.relacia, csrf: ""}, spolocny: p.spolocny?.povysenie ? {...p.spolocny, povysenie: p.spolocny.povysenie.meno} : p.spolocny});

// Server inej domácnosti smie nepovinné polia vynechať. Doplnia sa tu, obrazovky potom nemusia nič skúšať.
const PRAZDNE = {akcie: [], rezimy: [], stranky: [], domacnosti: [], kurenie: {}, odtiene: {biele: [], farby: []}};
function dopln(popis) {
  for (const [k, v] of Object.entries(PRAZDNE)) popis[k] = popis[k] || v;
  const zname = zoznam => (zoznam || []).filter(id => popis.prvky[id]);
  for (const i of popis.izby) i.prvky = zname(i.prvky);
  Object.assign(popis, {akcie: zname(popis.akcie), rezimy: zname(popis.rezimy)});
  if (!popis.hudba?.kde?.length || !popis.hudba.co?.length) popis.hudba = null;  // prázdna ponuka je to isté ako žiadna
  if (!popis.televizor?.klavesy) popis.televizor = null;
  return popis;
}

function prijmi(data) {
  const {stavy, stena, cas, ...prislo} = data, popis = dopln(prislo), csrf = popis.relacia.csrf, podpis = podpisPopisu(popis);
  // Po výpadku príde celý popis znova. Keď sa v ňom nič nezmenilo, obrazovka ani otvorený panel sa nestavajú odznova.
  if (podpis !== dom.podpis) Object.assign(dom, {popis, podpis});
  dom.popis.relacia.csrf = csrf;
  if (popis.spolocny?.povysenie) { dom.popis.spolocny.povysenie = popis.spolocny.povysenie; dom.zamkneSa = Date.now() + popis.spolocny.povysenie.sekund * 1000; }
  Object.assign(dom, {stavy, stena, cas, posun: cas - Date.now(), ide: true, zPamate: false});
  naposledy = Date.now();
  uloz(true);
}

function uloz(hned) {
  if (!hned && Date.now() - ulozene < 60000 || dom.popis?.spolocny?.povysenie) return;  // čo odomkol PIN, si tablet nepamätá
  ulozene = Date.now();
  try {
    const {popis, stavy, stena, cas} = dom;
    localStorage.setItem(PAMAT, JSON.stringify({...popis, relacia: {...popis.relacia, csrf: ""}, stavy, stena, cas}));
  } catch { /* bez úložiska sa po výpadku ukáže až čerstvý stav */ }
}

export function zabudni() {
  try { localStorage.removeItem(PAMAT); } catch { /* nebolo čo zabudnúť */ }
}

// Prvá obrazovka hneď: posledný známy stav, kým príde čerstvý.
export function zPamate() {
  try {
    const {stavy, stena, cas, ...popis} = JSON.parse(localStorage.getItem(PAMAT));
    if (popis.v !== 1) return false;
    dopln(popis);
    Object.assign(dom, {popis, podpis: podpisPopisu(popis), stavy, stena, cas, posun: 0, ide: false, zPamate: true});
    return true;
  } catch { return false; }
}

// Tablet na stene odtlačok ani heslo nemá, k domovu ho pridá odkaz z telefónu správcu. Obrazovku na to doplní tablet.js.
export const naParovanie = {f: null, ide: false};
const jeStena = () => { try { return !!globalThis.Obal || localStorage.getItem("app-forma") === "stena"; } catch { return !!globalThis.Obal; } };

// Server inej domácnosti prihlasuje kľúčom a prihlasovacie stránky nemá. Kým človek pridáva zariadenie alebo je odhlásené, dom sa nepýta. Obrazovku doplní zariadenie.js.
export const naOdhlasene = {f: null};
let stoji = false;
export function zastav() {
  stoji = true;
  clearTimeout(planovane);
  prud?.close();
  prud = null;
  Object.assign(dom, {popis: null, podpis: "", ide: false});
}
function odhlasene() {
  if (stoji) return;  // obrazovka, na ktorú človek práve pozerá, ostane
  zabudni();
  zastav();
  naOdhlasene.f?.();
}
kluc.priOdhlaseni(() => odhlasene());
export function zacni() {
  stoji = naParovanie.ide = false;
  pokus = 0;
  if (kluc.jeTu() && kluc.jeOdhlasene()) return odhlasene();
  if (zPamate()) oznam();
  spoj();
}
/* Odhlási toto zariadenie. Keď sa to nepodarí, skončí chybou a nič sa nezmení. */
export async function odhlas() {
  if (kluc.jeTu()) {
    const id = await kluc.mojeId();  // odhlasuje sa to, čo je tu teraz, nie to, čo sem niekto pridá, kým server odpovie
    let o;
    try { o = await posliFormular("/zariadenie/odhlas", {}); }
    catch (chyba) { if (kluc.jeOdhlasene()) return; throw chyba; }  // medzitým ho odhlásil správca, obrazovka to už povedala
    if (!o.ok) throw new Error("odhlásenie " + o.status);  // kým server neskončí reláciu aj kľúč, zariadenie sa za odhlásené nevydáva
    if (await kluc.zmaz(id)) odhlasene();
    return;
  }
  zabudni();
  await posliFormular("/odhlasenie", {}).catch(() => {});
  location.replace("/prihlasenie");
}

function prihlas() {
  if (kluc.jeTu()) return odhlasene();
  zabudni();
  if (naParovanie.f && jeStena()) { clearTimeout(planovane); Object.assign(dom, {popis: null, podpis: "", ide: false}); return naParovanie.f(); }
  try { sessionStorage.setItem("app-spat", "prihlasenie"); } catch { /* po prihlásení sa otvorí portál */ }
  location.replace("/prihlasenie");
}

async function poziadaj(adresa, volby, limit) {
  const zrus = new AbortController(), stop = setTimeout(() => zrus.abort(), limit);
  try { return await fetch(adresa, {cache: "no-store", signal: zrus.signal, ...volby, headers: {Accept: "application/json", ...volby.headers}}); }
  finally { clearTimeout(stop); }
}

async function ziadost(adresa, {odpovie401, ...volby} = {}, limit = 10000) {
  const neprihlasena = o => o.status === 401 && !odpovie401 || o.redirected && new URL(o.url).pathname === "/prihlasenie";
  let o = await poziadaj(adresa, volby, limit);
  if (neprihlasena(o) && kluc.jeTu() && await kluc.prihlas()) o = await poziadaj(adresa, volby, limit);  // zopakuje sa len raz
  if (neprihlasena(o)) { prihlas(); throw new Error("prihlásenie"); }
  return o;
}

export async function nacitaj() {
  const o = await ziadost("/app/dom.json");
  // Vypnutá aplikácia odovzdá obrazovku portálu, ten beží ďalej. Server bez portálu ešte len čaká na založenie domácnosti.
  if (o.status === 503 && (await o.json().catch(() => ({}))).vypnuta && !kluc.jeTu()) location.replace("/");
  if (!o.ok) throw new Error(String(o.status));
  const data = await o.json();
  if (stoji) throw new Error("obrazovka čaká na človeka");
  prijmi(data);
  pokus = 0;
  oznam();
}

/* Úkony spoločného tabletu. Zlý PIN je tiež 401, ale prihlásenie tabletu ním nekončí. */
export async function tablet(adresa, polia = {}) {
  if (!dom.ide) return {chyba: "Dom teraz neodpovedá, skúste to, prosím, o chvíľu."};
  try { return await (await posliFormular(adresa, polia, 15000, {odpovie401: true})).json(); } catch { return {chyba: "Spojenie sa prerušilo. Skúste to, prosím, znova."}; }
}

function vypadok() {
  if (naParovanie.ide || stoji) return;
  prud?.close();
  prud = null;
  if (dom.ide) { dom.ide = false; oznam(); }
  clearTimeout(planovane);
  planovane = setTimeout(spoj, [500, 1500, 3000, 6000, 12000, 20000][Math.min(pokus++, 5)]);
}

export async function spoj() {
  if (stoji) return;
  clearTimeout(planovane);
  prud?.close();
  prud = null;
  try { await nacitaj(); } catch { return vypadok(); }
  const p = prud = new EventSource("/app/prud");
  p.addEventListener("zmena", u => {
    bezPrudu = 0;
    const {stavy, stena, prec, cas} = JSON.parse(u.data);
    Object.assign(dom.stavy, stavy);
    Object.assign(dom.stena, stena);
    for (const k of prec?.stavy || []) delete dom.stavy[k];
    for (const k of prec?.stena || []) delete dom.stena[k];
    Object.assign(dom, {cas, posun: cas - Date.now(), ide: true});
    naposledy = Date.now();
    uloz(false);
    oznam();
  });
  p.addEventListener("ozvena", u => { naposledy = Date.now(); dom.cas = +u.data; dom.posun = dom.cas - naposledy; });
  p.addEventListener("popis", () => { naposledy = Date.now(); nacitaj().catch(vypadok); });
  // Server prúd po čase ukončí zámerne. Nie je to výpadok: údaje sa načítajú hneď a o chvíľu sa otvorí nový.
  p.addEventListener("koniec", () => { p.close(); if (prud !== p) return; prud = null; nacitaj().then(() => { clearTimeout(planovane); planovane = setTimeout(spoj, 500); }, vypadok); });
  // Prúd môže zastaviť sieť po ceste, aj keď dom odpovedá. Vtedy sa pýtame sami najneskôr každých päť sekúnd. Výpadok ohlási až neúspešné načítanie.
  p.onerror = () => { if (prud !== p) return; p.close(); prud = null; clearTimeout(planovane); planovane = setTimeout(spoj, Math.min(5000, 400 * 2 ** bezPrudu++)); };
}

export function strazSpojenie() {
  setInterval(() => { if (prud && Date.now() - naposledy > 40000) vypadok(); }, 5000);
  const hned = () => { if (!document.hidden && (!prud || Date.now() - naposledy > 20000)) { pokus = 0; spoj(); } };
  document.addEventListener("visibilitychange", hned);
  addEventListener("online", hned);
  addEventListener("offline", vypadok);
}

/* Povel. Voľba je vidno hneď, platí až stav, ktorý pošle dom. Odpoveď: {ok, sprava, potvrdenie}. */
export async function povel(id, akcia, hodnota, {ocakavam, ...dalsie} = {}) {
  if (!dom.ide) return {ok: false, sprava: "Dom teraz neodpovedá, povel sa neodoslal."};
  const moj = ocakavam ? {...ocakavam, caka: true} : {caka: true};
  caka.set(id, moj);
  oznam();
  const koniec = () => { if (caka.get(id) === moj) caka.delete(id); };
  try {
    const data = await (await posliFormular("/dom/povel", {prvok: id, akcia, ...(hodnota == null ? {} : {hodnota: String(hodnota)}), ...dalsie}, 25000)).json();
    for (const [k, v] of Object.entries(data.stavy || {})) if (k in dom.stavy && prvok(k)) dom.stavy[k] = v;
    return data;
  } catch (chyba) {
    return {ok: false, sprava: chyba.name === "AbortError" ? "Dom neodpovedal včas. Pozrite sa, prosím, či sa to stalo." : "Spojenie sa prerušilo, povel možno neprešiel."};
  } finally { koniec(); oznam(); }
}

// Znak relácie sa po prihlásení v inom okne vymení. Vtedy si aplikácia vypýta nový a požiadavku zopakuje.
export async function posliFormular(adresa, polia, limit, volby) {
  const posli = () => ziadost(adresa, {...volby, method: "POST", body: new URLSearchParams({csrf: dom.popis.relacia.csrf, ...polia})}, limit);
  const o = await posli();
  if (o.status !== 403 || o.headers.get("X-Portal-Chyba") !== "csrf") return o;
  dom.popis.relacia.csrf = (await (await ziadost("/relacia.json")).json()).csrf;
  return posli();
}

/* Údaje mimo prúdu: nákup, rozhovor, budík, upozornenia. Bez `polia` len číta. Vždy vráti {ok, sprava, …}. */
export async function vybav(adresa, polia, limit) {
  if (!dom.ide) return {ok: false, sprava: "Dom teraz neodpovedá, skúste to, prosím, o chvíľu."};
  try { return await (await (polia ? posliFormular(adresa, polia, limit) : ziadost(adresa, {}, limit))).json(); }
  catch { return {ok: false, sprava: polia ? "Spojenie sa prerušilo. Pozrite sa, prosím, či sa zmena uložila." : "Spojenie sa prerušilo. Skúste to, prosím, znova."}; }
}
