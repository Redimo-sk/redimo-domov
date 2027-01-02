import {nastavPasmo} from "./zaklad.js";
// Spojenie s domom: celý popis raz, potom len zmeny. Bez spojenia platia posledné údaje aj s časom, z ktorého sú.
import * as kluc from "./kluc.js";

const PAMAT = "app-stav-tabletu";
try { localStorage.removeItem("app-posledny-stav"); } catch { /* stará kópia mohla obsahovať osobné údaje */ }
export const dom = {popis: null, podpis: "", zamkneSa: 0, stavy: {}, stena: {}, cas: 0, udaje: 0, posun: 0, ide: false, zPamate: false};  // udaje = kedy stavy oznámil dom, 0 = neodpovedá
const caka = new Map();  // prvok → stav, ktorý človek práve zvolil a dom ho ešte nepotvrdil
const pocuvaci = new Set();
let prud = null, pokus = 0, bezPrudu = 0, planovane = 0, naposledy = 0, ulozene = 0, spajanie = 0;
// Zámok vlastného telefónu dopĺňa zamok.js: `over` povie, či sa dom smie ukázať, `zamkni` zakryje obrazovku. Bez neho sa nič nezmení.
export const brana = {over: null, zamkni: null, zavri: null, zamyka: false, zamknute: false};

export const pocuvaj = f => { pocuvaci.add(f); return () => pocuvaci.delete(f); };
export const oznam = () => { skontrolujCakania(); pocuvaci.forEach(f => f()); };
export const teraz = () => new Date(Date.now() + dom.posun);
export const asistentka = () => dom.popis?.asistentka || "Asistentka";
export const prvok = id => dom.popis?.prvky[id];
export const stav = id => ({dostupny: false, zapnuty: false, hodnota: null, ...dom.stavy[id], ...caka.get(id)});
/* Kam prepne ďalšie ťuknutie. Kým dom povel nepotvrdil, zopakuje ho a neobráti: kto ťukne znova, chce to isté. */
export const prepnut = s => s.opakuj ? s.zapnuty : !s.zapnuty;

// Povely, ktoré dom hneď nepotvrdil. Výsledok sa hľadá len v stavoch, ktoré aj tak chodia, najviac 15 sekúnd.
const CAKA_MS = 15000, cakania = new Set();
const poradia = new Map();  // prvok alebo jeho možnosť → číslo posledného povelu, ktorý sa ich týka
let poradie = 0;
/* Prvok patrí povelu `cislo`, len keď ho nedostal novší. Staršie čakanie na ňom sa skončí. */
function prevezmi(kluc, cislo) {
  const posledne = poradia.get(kluc) ?? 0;
  if (posledne < cislo) {
    poradia.set(kluc, cislo);
    caka.delete(kluc);
  }
  return posledne <= cislo;
}
/* Splnené je presne to, čo človek chcel, alebo blízka hodnota, ktorú si zariadenie zaokrúhlilo. Tá však musí byť k želanej
   bližšie než hodnota pred povelom (`bolo`): pri zmene zo 40 na 41 % nie je splnené 40 ani 42 %. */
function plati(chcem, je, presnost, bolo) {
  const farba = Array.isArray(chcem);  // odtieň dookola a sýtosť
  if (chcem && typeof chcem === "object" && !farba) return !!je && Object.entries(chcem).every(([k, x]) => plati(x, je[k], presnost, bolo?.[k]));
  if (chcem === (je ?? null)) return true;
  if (chcem == null || typeof chcem === "boolean" || je == null || je === "") return false;
  const posun = (a, b) => [a].flat().map((x, i) => farba && !i ? ((x - [b].flat()[i]) % 360 + 540) % 360 - 180 : x - [b].flat()[i]);
  if (!posun(je, chcem).every(x => Math.abs(x) <= presnost)) return false;
  const dlzka = x => Math.hypot(...x), cesta = dlzka(posun(chcem, bolo ?? chcem));
  return !cesta || dlzka(posun(je, chcem)) < cesta;
}
function skontrolujCakania() {
  for (const w of [...cakania]) {
    const moje = w.ciele.filter(c => caka.get(c.kluc) === c.znak);  // čo medzitým dostalo novší povel, patrí už jemu
    const cerstve = dom.ide && dom.udaje > w.odoslane;  // čo dom oznámil pred povelom, ho nepotvrdzuje
    const splnene = cerstve && moje.every(({id, chcem}) => {
      const s = dom.stavy[id];
      return s && (chcem.funkcie || s.dostupny) && plati(chcem, s, w.presnost, w.povodne?.[id]);
    });
    if (moje.length && !splnene && !w.uplynulo) continue;
    cakania.delete(w);
    clearTimeout(w.stop);
    for (const c of moje) caka.delete(c.kluc);
    w.vybav(!moje.length ? null : splnene ? {ok: true, sprava: w.hotovo}
      : {ok: false, sprava: cerstve ? "Zariadenie zatiaľ nereaguje. Skúste to o chvíľu znova."
        : dom.ide ? "Dom neodpovedal včas. Pozrite sa, prosím, či sa to stalo." : "Spojenie sa prerušilo, povel možno neprešiel."});
  }
}
/* Sľub výsledku povelu, null = nahradil ho novší. `volba` je kľúč ďalšej možnosti, tá čaká sama za seba. */
function pockaj({ciel, presnost = 0, hotovo, povodne, odoslane}, prvokPovelu, ocakavam, volba, cislo) {
  const moje = Object.entries(ciel).filter(([id, chcem]) => prevezmi(chcem.funkcie ? volba : id, cislo));
  if (!moje.length || !dom.popis) return Promise.resolve(null);  // bez popisu je obrazovka medzitým zamknutá
  const w = {presnost, hotovo, povodne, odoslane, uplynulo: false, ciele: moje.map(([id, chcem]) => {
    // Čo aplikácia sama neukázala dopredu (zámok), neukáže ani teraz.
    const ukaz = prvok(id)?.druh === "zamok" || chcem.funkcie || id === prvokPovelu && !ocakavam ? {} : id === prvokPovelu ? {...ocakavam, ...chcem} : chcem;
    const znak = {...ukaz, caka: true, dlho: true, opakuj: "zapnuty" in ukaz && Object.keys(chcem).length === 1};
    const kluc = chcem.funkcie ? volba : id;
    caka.set(kluc, znak);
    return {id, chcem, kluc, znak};
  })};
  const od = Date.now(), lehota = () => { w.uplynulo = true; oznam(); };
  return new Promise(vybav => {
    w.vybav = vybav;
    // Uspatý telefón sa vráti až po lehote a so starými stavmi. Najprv dostane chvíľu načítať čerstvé, inak by zariadenie obvinil neprávom.
    w.stop = setTimeout(() => { if (Date.now() - od > CAKA_MS + 2000) w.stop = setTimeout(lehota, 3000); else lehota(); }, CAKA_MS);
    cakania.add(w);
  });
}

// Koľko sekúnd ostáva do zamknutia tabletu, sa mení stále. Dom sa tým nemení.
const podpisPopisu = p => JSON.stringify({...p, relacia: {...p.relacia, csrf: ""}, spolocny: p.spolocny?.povysenie ? {...p.spolocny, povysenie: p.spolocny.povysenie.osoba} : p.spolocny});

// Server inej domácnosti smie nepovinné polia vynechať. Doplnia sa tu, obrazovky potom nemusia nič skúšať.
const PRAZDNE = {akcie: [], rezimy: [], stranky: [], domacnosti: [], kurenie: {}, odtiene: {biele: [], farby: []}};
function dopln(popis) {
  for (const [k, v] of Object.entries(PRAZDNE)) popis[k] = popis[k] || v;
  popis.odtiene = {biele: [], farby: [], ...popis.odtiene};
  const zname = zoznam => (zoznam || []).filter(id => popis.prvky[id]);
  for (const i of popis.izby) i.prvky = zname(i.prvky);
  Object.assign(popis, {akcie: zname(popis.akcie), rezimy: zname(popis.rezimy)});
  if (!popis.hudba?.kde?.length || !popis.hudba.co?.length) popis.hudba = null;  // prázdna ponuka je to isté ako žiadna
  if (!Object.keys(popis.televizor?.klavesy || {}).length && !popis.televizor?.aplikacie?.length) popis.televizor = null;
  for (const p of Object.values(popis.prvky)) if (p.svetlo) {
    if (!p.svetlo.rezimy) p.svetlo.rezimy = [];
    if (!p.svetlo.biela && !p.svetlo.farba && !p.svetlo.rezimy.length) delete p.svetlo;
  }
  const osobny = !popis.spolocny?.tablet;
  const dospely = osobny && ["vlastnik", "dospely"].includes(popis.relacia.uloha);
  if (!dospely) popis.priebeh = popis.poloha = false;
  if (!osobny || !popis.relacia.spravca) popis.zariadenia = false;
  if (!popis.prepinanie || !popis.relacia.vazba) popis.domacnosti = [];
  if (!osobny) popis.zamok = false;
  if (!osobny) popis.lista = popis.stranky = [];
  if (!osobny && popis.spolocny.podlazie == null) popis.podorys = null;
  if (osobny && !dospely) popis.podorys = null;
  nastavPasmo(popis.pasmo);
  return popis;
}

// Android počíta aj spánok. Posun hodín dozadu nesmie predĺžiť lehotu.
export const beh = () => globalThis.Obal?.uplynulo?.() ?? performance.now();
let koniec = Infinity, ziadane = 0, prijate = 0, budik;
export const zostava = () => Math.min(dom.zamkneSa - Date.now(), koniec - beh());
export function nastavLehotu(p, od = beh()) {
  clearTimeout(budik);
  koniec = od + p.sekund * 1000;
  dom.zamkneSa = Date.now() + koniec - beh();
  budik = setTimeout(() => brana.vyprsanie?.(), Math.max(0, zostava()));
}

function prijmi(data, od) {
  const {stavy, stena, cas, udaje, ...prislo} = data, popis = dopln(prislo), csrf = popis.relacia.csrf, podpis = podpisPopisu(popis);
  // Po výpadku príde celý popis znova. Keď sa v ňom nič nezmenilo, obrazovka ani otvorený panel sa nestavajú odznova.
  if (podpis !== dom.podpis) {
    Object.assign(dom, {popis, podpis});
    const upozornenia = !!popis.upozornenia && !popis.spolocny?.tablet;
    navigator.serviceWorker?.ready.then(r => r.active?.postMessage({upozornenia})).catch(() => {});
  }
  dom.popis.relacia.csrf = csrf;
  globalThis.RedimoInstalacia?.povol?.(!popis.novaapp);
  // Obnova CSRF iného formulára nesmie zmeniť autora otvorenej otázky.
  Object.defineProperty(dom.popis.relacia, "csrfPopisu", {value: csrf, configurable: true});
  if (popis.spolocny?.povysenie) { dom.popis.spolocny.povysenie = popis.spolocny.povysenie; nastavLehotu(popis.spolocny.povysenie, od); }
  Object.assign(dom, {stavy, stena, cas, udaje: udaje || 0, posun: cas - Date.now(), ide: true, zPamate: false});
  naposledy = Date.now();
  uloz(true);
}

function uloz(hned) {
  const {popis, stavy, stena, cas} = dom;
  if (!popis?.spolocny?.tablet) {
    if (hned) zmazStav();
    return;
  }
  if (!hned && Date.now() - ulozene < 60000 || popis.spolocny.povysenie || popis.zamok || brana.zamyka) return;
  ulozene = Date.now();
  try {
    // Bez spojenia stačia izby a ich merania. Ľudia, nákup, hodiny, kalendár, zariadenia ani názov domácnosti sa neukladajú.
    const merania = popis.izby.map(({id, nazov}) => {
      const {teplota, kedy, svieti} = stavy[id] || {};
      return {nazov, teplota, kedy, svieti};
    });
    localStorage.setItem(PAMAT, JSON.stringify({v: popis.v, spolocny: {tablet: true}, pasmo: popis.pasmo,
      merania, stena: {pocasie: stena.pocasie, alarm: stena.alarm}, cas}));
  } catch { /* bez úložiska sa po výpadku ukáže až čerstvý stav */ }
}

export const priZabudnuti = new Set();  // čo má pri odhlásení zmiznúť z obrazovky
export function zabudni() {
  priZabudnuti.forEach(zmaz => zmaz());
  zmazStav();
}
function zmazStav() {
  try { localStorage.removeItem(PAMAT); } catch { /* nebolo čo zabudnúť */ }
}

// Prvá obrazovka hneď: posledný známy stav, kým príde čerstvý.
export function zPamate() {
  try {
    const {merania, stena, cas, ...popis} = JSON.parse(localStorage.getItem(PAMAT));
    if (!popis.spolocny?.tablet || popis.spolocny.povysenie || popis.v !== 1) return false;
    const izby = merania.map(({nazov}, i) => ({id: String(i), nazov: nazov || "Miestnosť " + (i + 1), prvky: []}));
    const stavy = {...merania};
    dopln(Object.assign(popis, {izby, prvky: {}, relacia: {}, domacnost: {}}));
    Object.assign(dom, {popis, podpis: podpisPopisu(popis), stavy, stena, cas, posun: 0, ide: false, zPamate: true});
    return true;
  } catch { return false; }
}

// Tablet na stene odtlačok ani heslo nemá, k domovu ho pridá odkaz z telefónu správcu. Obrazovku na to doplní tablet.js.
export const naParovanie = {f: null, ide: false};

// Server inej domácnosti prihlasuje kľúčom a prihlasovacie stránky nemá. Kým človek pridáva zariadenie alebo je odhlásené, dom sa nepýta. Obrazovku doplní pridaniezariadenia.js.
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
  brana.zavri?.();
  zatvor();
  if (globalThis.Obal) koniecRelacie();
  zabudni();
  zastav();
  naOdhlasene.f?.();
}
kluc.priOdhlaseni(() => odhlasene());
kluc.priZamknuti(() => brana.zamkni?.());
function telefon() {
  try { return !!globalThis.Obal && JSON.parse(globalThis.Obal.stav()).telefon === true; } catch { return false; }
}

export function potvrdenyKoniec(o) {
  return o.status === 401 || o.status === 403 && o.headers.get("X-Portal-Chyba") === "koniec-relacie";
}

function koniecRelacie() {
  const obal = globalThis.Obal;
  if (obal.koniecRelacie) obal.koniecRelacie();
  else {  // aj vydanie 5 môže dostať novú stránku pred aktualizáciou obalu
    obal.zabudniKluc?.();
    obal.pozadie?.("");
  }
}

export function zacni() {
  stoji = naParovanie.ide = false;
  pokus = 0;
  if (kluc.jeTu() && kluc.jeOdhlasene()) return odhlasene();
  if (telefon()) zmazStav();
  else if (zPamate()) oznam();
  spoj();
}
/* Odhlási toto zariadenie. Keď sa to nepodarí, skončí chybou a nič sa nezmení. */
export async function odhlas() {
  if (kluc.jeTu()) {
    const id = await kluc.mojeId();  // odhlasuje sa to, čo je tu teraz, nie to, čo sem niekto pridá, kým server odpovie
    let o;
    try { o = await posliFormular("/zariadenie/odhlas", {}); }
    catch (chyba) { if (kluc.jeOdhlasene()) return; throw chyba; }  // medzitým ho odhlásil správca, obrazovka to už povedala
    if (!o.ok || (await o.json()).ok !== true) throw new Error("odhlásenie " + o.status);  // kým server neskončí reláciu aj kľúč, zariadenie sa za odhlásené nevydáva
    if (await kluc.zmaz(id)) odhlasene();
    return;
  }
  throw new Error("Chýba prihlásenie kľúčom.");
}

export function prihlas() { odhlasene(); }

async function poziadaj(adresa, {odchod, ...volby}, limit) {
  const zrus = new AbortController(), stop = setTimeout(() => zrus.abort(), limit);
  if (odchod?.aborted) zrus.abort();
  odchod?.addEventListener("abort", () => zrus.abort(), {once: true});  // platí aj pre telo odpovede, preto sa po hlavičkách neodpája
  try { return await fetch(adresa, {redirect: "error", cache: "no-store", signal: zrus.signal, ...volby, headers: {Accept: "application/json", ...volby.headers}}); }
  finally { if (!odchod) clearTimeout(stop); }
}

async function ziadost(adresa, {odpovie401, ...volby} = {}, limit = 10000) {
  const neprihlasena = o =>
    potvrdenyKoniec(o) && !(odpovie401 && o.status === 401) ||
    adresa === "/app/dom.json" && o.status === 403 && o.headers.get("X-Portal-Chyba") !== "csrf" ||
    o.redirected;
  let o = await poziadaj(adresa, volby, limit);
  if (neprihlasena(o) && kluc.jeTu() && await kluc.prihlas()) o = await poziadaj(adresa, volby, limit);  // zopakuje sa len raz
  if (neprihlasena(o)) { prihlas(potvrdenyKoniec(o)); throw new Error("prihlásenie"); }
  if (o.status === 423 && !odpovie401 && brana.zamkni) { brana.zamkni(await o.json().catch(() => ({}))); throw new Error("zamknuté"); }
  return o;
}

export async function nacitaj() {
  const moja = ++ziadane, od = beh();
  const o = await ziadost("/app/dom.json");
  if (!o.ok) throw new Error(String(o.status));
  const data = await o.json();
  if (brana.zamknute) throw new Error("zamknuté");  // odpoveď, ktorá prišla až po zamknutí
  if (stoji) throw new Error("obrazovka čaká na človeka");
  if (moja < prijate) throw new Error("starý popis");
  if (data.zamok && !data.spolocny?.tablet && brana.over && !await brana.over()) throw new Error("Zamknuté");
  if (moja < prijate || stoji || brana.zamknute) throw new Error("Neaktuálny popis");
  const p = data.spolocny?.povysenie;
  if (p && !(od + p.sekund * 1000 > beh())) throw new Error("vypršaný popis");
  prijate = moja;
  if (dom.popis?.spolocny?.povysenie && dom.popis.spolocny.povysenie.id !== p?.id) {
    clearTimeout(budik);
    dom.zamkneSa = 0;
    brana.vyprsanie?.(true);
  }
  prijmi(data, od);
  if (data.spolocny?.tablet) globalThis.Obal?.spojene?.();
  pokus = 0;
  oznam();
}

/* Úkony spoločného tabletu. Zlý PIN je tiež 401, ale prihlásenie tabletu ním nekončí. */
export async function tablet(adresa, polia = {}) {
  if (!dom.ide) return {chyba: "Dom teraz neodpovedá, skúste to, prosím, o chvíľu."};
  try { return await (await posliFormular(adresa, polia, 15000, {odpovie401: true})).json(); } catch { return {chyba: "Spojenie sa prerušilo. Skúste to, prosím, znova."}; }
}

function vypadok() {
  if (naParovanie.ide || stoji || brana.zamknute) return;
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
  const moje = ++spajanie;  // novší pokus nahradí ten, ktorý ešte čaká na overenie
  try {
    if (dom.popis?.zamok && brana.over && !await brana.over()) return;
    if (moje !== spajanie) return;
    await nacitaj();
  } catch { return moje === spajanie ? vypadok() : undefined; }
  if (moje !== spajanie || brana.zamknute) return;
  // Kto teraz nepatrí do žiadnej domácnosti, nemá čo sledovať. Raz za minútu sa pozrie, či ho správca nepridal.
  if (dom.popis?.domacnost?.id === null) { planovane = setTimeout(spoj, 60000); return; }
  const p = prud = new EventSource("/app/prud");
  p.addEventListener("zmena", u => {
    if (prud !== p) return;
    bezPrudu = 0;
    const {stavy, stena, prec, cas, udaje} = JSON.parse(u.data);
    Object.assign(dom.stavy, stavy);
    Object.assign(dom.stena, stena);
    if (Array.isArray(prec)) for (const k of prec) { delete dom.stavy[k]; delete dom.stena[k]; }
    for (const k of prec?.stavy || []) delete dom.stavy[k];
    for (const k of prec?.stena || []) delete dom.stena[k];
    Object.assign(dom, {cas, udaje: udaje || 0, posun: cas - Date.now(), ide: true});
    naposledy = Date.now();
    uloz(false);
    oznam();
  });
  p.addEventListener("ozvena", u => { if (prud !== p) return; const o = JSON.parse(u.data); naposledy = Date.now(); dom.cas = o.cas ?? o; dom.posun = dom.cas - naposledy; });
  p.addEventListener("popis", () => { if (prud !== p) return; naposledy = Date.now(); nacitaj().catch(vypadok); });
  // Server prúd po čase ukončí zámerne. Nie je to výpadok: údaje sa načítajú hneď a o chvíľu sa otvorí nový.
  p.addEventListener("koniec", () => { p.close(); if (prud !== p) return; prud = null; nacitaj().then(() => { clearTimeout(planovane); planovane = setTimeout(spoj, 500); }, vypadok); });
  // Prúd môže zastaviť sieť po ceste, aj keď dom odpovedá. Vtedy sa pýtame sami najneskôr každých päť sekúnd. Výpadok ohlási až neúspešné načítanie.
  p.onerror = () => { if (prud !== p) return; p.close(); prud = null; clearTimeout(planovane); planovane = setTimeout(spoj, Math.min(5000, 400 * 2 ** bezPrudu++)); };
}

/* Zamknutá obrazovka o dome nič nevie: koniec prúdu, pokusov aj údajov v pamäti stránky. */
export function zatvor() {
  prijate = ++ziadane;
  clearTimeout(budik);
  dom.zamkneSa = 0;
  spajanie++;
  clearTimeout(planovane);
  prud?.close();
  prud = null;
  caka.clear();
  skontrolujCakania();
  Object.assign(dom, {popis: null, podpis: "", stavy: {}, stena: {}, ide: false, zPamate: false});
}

export function strazSpojenie() {
  setInterval(() => { if (prud && Date.now() - naposledy > 40000) vypadok(); }, 5000);
  const hned = () => { if (!document.hidden && (!prud || Date.now() - naposledy > 20000)) { pokus = 0; spoj(); } };
  document.addEventListener("visibilitychange", hned);
  addEventListener("online", hned);
  addEventListener("offline", vypadok);
}

/* Povel. Voľba je vidno hneď, platí až stav, ktorý pošle dom. Odpoveď: {ok, sprava, potvrdenie}, pri pomalom zariadení aj sľub `vysledok`. */
export async function povel(id, akcia, hodnota, {ocakavam, ...dalsie} = {}) {
  if (!dom.ide) return {ok: false, sprava: "Dom teraz neodpovedá, povel sa neodoslal."};
  if (prvok(id)?.druh === "zamok") ocakavam = undefined;
  const volba = dalsie.entita && id + " " + dalsie.entita;
  const cislo = ++poradie;
  poradia.set(volba || id, cislo);
  if (volba) caka.delete(volba);
  const kde = volba && caka.has(id) ? volba : id;  // zmena ďalšej možnosti neruší čakanie na vypínač
  const moj = {...ocakavam, caka: true, opakuj: !!ocakavam && !!stav(id).opakuj};
  caka.set(kde, moj);
  oznam();
  const koniec = () => { if (caka.get(kde) === moj) caka.delete(kde); };
  try {
    const kontext = dom.popis?.domacnost?.id;
    const polia = {prvok: id, akcia, ...(hodnota == null ? {} : {hodnota: String(hodnota)}), ...dalsie};
    if (dom.popis.prepinanie && kontext != null) Object.assign(polia, {kontext, vazba: dom.popis.relacia.vazba});
    const data = await (await posliFormular("/dom/povel", polia, 25000)).json();
    if (kontext !== dom.popis?.domacnost?.id) return {ok: false, sprava: "Domácnosť sa zmenila."};
    if (poradia.get(volba || id) !== cislo) return {ok: false, nahradeny: true};
    if (!(data.udaje < dom.udaje)) {  // odpoveď sa môže oneskoriť za novšími stavmi z prúdu
      for (const [k, v] of Object.entries(data.stavy || {})) if (k in dom.stavy && prvok(k)) dom.stavy[k] = v;
    }
    if (data.vypadok) dom.udaje = 0;
    else if (data.udaje > dom.udaje) dom.udaje = data.udaje;
    const hlasenia = data.stavy?.dom;  // vybavené alebo stíšené hlásenie zmizne hneď, nie až s ďalšou zmenou v dome
    if (hlasenia?.pozor && dom.stena?.pozor) {
      const este = new Set(hlasenia.pozor.map(u => u.id));
      dom.stena.pozor = dom.stena.pozor.filter(u => este.has(u.id));
      dom.stena.tiche = hlasenia.tiche || [];
    }
    for (const k of data.prvky || []) prevezmi(k, cislo);
    if (data.caka && data.ciel) data.vysledok = pockaj(data, id, ocakavam, volba, cislo);
    return data;
  } catch (chyba) {
    return {ok: false, sprava: chyba.name === "AbortError" ? "Dom neodpovedal včas. Pozrite sa, prosím, či sa to stalo." : "Spojenie sa prerušilo, povel možno neprešiel."};
  } finally { koniec(); oznam(); }
}

// Znak relácie sa po prihlásení v inom okne vymení. Vtedy si aplikácia vypýta nový a požiadavku zopakuje.
export async function posliFormular(adresa, polia, limit, volby) {
  const povodny = dom.popis;
  const posli = () => ziadost(adresa, {...volby, method: "POST", body: new URLSearchParams({csrf: dom.popis.relacia.csrf, ...polia})}, limit);
  const o = await posli();
  if (o.status !== 403 || o.headers.get("X-Portal-Chyba") !== "csrf") return o;
  const obnova = await ziadost("/relacia.json");
  if (polia.vazba && obnova.headers.get("X-Portal-Vazba") !== polia.vazba) {
    return new Response(JSON.stringify({ok: false, sprava: "Obnovte stránku, prosím."}), {status: 403});
  }
  const nove = await obnova.json();
  if (povodny !== dom.popis) return o;
  dom.popis.relacia.csrf = nove.csrf;
  return posli();
}

/* Údaje mimo prúdu: nákup, rozhovor, budík, upozornenia. Bez `polia` len číta. Vždy vráti {ok, sprava, …}. */
export async function vybav(adresa, polia, limit, odchod) {
  if (!dom.ide) return {ok: false, sprava: "Dom teraz neodpovedá, skúste to, prosím, o chvíľu."};
  const viazane = adresa === "/app/nakup" || adresa === "/app/rozhovor";
  const kontext = dom.popis?.domacnost?.id;
  const popis = dom.popis, csrf = popis?.relacia?.csrf;
  let vazba = popis?.relacia?.vazba;
  const odomkol = p => p?.spolocny?.povysenie?.id;
  const pin = odomkol(popis);
  const obnov = {ok: false, sprava: "Obnovte stránku, prosím."};
  if (viazane && vazba) {
    if (polia && "vazba" in polia && polia.vazba !== vazba &&
        !(polia.vazba && polia.vazba === popis?.relacia?.predoslaVazba)) return obnov;
    if (polia) polia = {...polia, ...(kontext && {kontext}), vazba: vazba || ""};
    else if (kontext) adresa += "?" + new URLSearchParams({kontext});
  }
  try {
    let odpoved = polia ? await posliFormular(adresa, polia, limit)
      : await ziadost(adresa, viazane && vazba ? {headers: {"X-Portal-Vazba": vazba}} : {odchod}, limit);
    if (odchod && [401, 403, 404].includes(odpoved.status)) return {ok: false, zakaz: true};
    if (viazane && polia && odpoved.status === 403 && odpoved.headers.get("X-Portal-Obnova") === "vazba") {
      // CSRF patrí prihláseniu. Na spoločnom tablete navyše porovnáme konkrétne odomknutie.
      const novy = await ziadost("/app/dom.json").then(o => o.ok ? o.json() : null).catch(() => null);
      if (!novy) return obnov;
      if (!csrf || (popis.relacia.csrfPopisu && popis.relacia.csrfPopisu !== csrf) || !kontext || dom.popis !== popis || !dom.ide || popis.relacia.csrf !== csrf ||
          popis.relacia.vazba !== vazba || popis.domacnost?.id !== kontext || odomkol(popis) !== pin ||
          novy.relacia?.csrf !== csrf || novy.domacnost?.id !== kontext || !novy.relacia.vazba ||
          novy.spolocny?.tablet !== popis.spolocny?.tablet || odomkol(novy) !== pin ||
          novy.relacia.meno !== popis.relacia.meno || novy.relacia.osoba !== popis.relacia.osoba) return obnov;
      // Otvorený panel drží pôvodnú väzbu. Náhrada platí iba v tomto popise a neukladá sa.
      Object.defineProperty(popis.relacia, "predoslaVazba", {value: vazba, configurable: true});
      popis.relacia.vazba = vazba = novy.relacia.vazba;
      odpoved = await ziadost(adresa, {method: "POST", body: new URLSearchParams({...polia, csrf, vazba})}, limit);
      if (odpoved.status === 403) return obnov;
    }
    const data = await odpoved.json();
    if (viazane && (kontext !== dom.popis?.domacnost?.id || vazba !== dom.popis?.relacia?.vazba)) return obnov;
    return data;
  }
  catch { return {ok: false, sprava: polia ? "Spojenie sa prerušilo. Pozrite sa, prosím, či sa zmena uložila." : "Spojenie sa prerušilo. Skúste to, prosím, znova."}; }
}
