import {merace} from "./merace.js";
// Panely ovládania: svetlá, teplo, hudba, televízor, rutiny, izba, plán dňa a domácnosť. Rovnaké pre stenu aj telefón.
import {h, ikona, vymenIkonu, text, znak, aria, skry, zoznam, stupne, cislo, pocet, hodiny, datum, denSlovom, merane, velke} from "./zaklad.js";
import {dom, stav, prvok, povel, pocuvaj, posliFormular, vybav, teraz, zabudni, odhlas} from "./spojenie.js";

const NECINNOST = 75000;
const hlaska = h("output.hlaska", {role: "status", hidden: true});
let schovaj = 0;
export function povedz(veta, zle = false) {
  clearTimeout(schovaj);
  hlaska.textContent = veta;
  hlaska.classList.toggle("zle", zle);
  hlaska.hidden = !veta;
  schovaj = setTimeout(() => { hlaska.hidden = true; }, zle ? 9000 : 4500);
}

// Otázka pred úkonom, ktorý zasiahne celý byt. Znenie aj potvrdenie pochádza zo servera.
const otazkaText = h("p.o-text", {id: "otazka-text"});
const otazka = h("dialog.otazka", {"aria-labelledby": "otazka-text"}, otazkaText, h("form.o-volby", {method: "dialog"},
  h("button.tl", {value: "nie"}, "Nie"), h("button.tl.hlavne", {value: "ano"}, "Áno")));
function spytajSa(veta) {
  otazkaText.textContent = veta;
  otazka.returnValue = "nie";
  otazka.showModal();
  return new Promise(hotovo => otazka.addEventListener("close", () => hotovo(otazka.returnValue === "ano"), {once: true}));
}

export async function vykonaj(id, akcia, hodnota, {potvrdit, oznam, ...volby} = {}) {  // prvé dve sú len pre aplikáciu, server ich nedostane
  let o = await povel(id, akcia, hodnota, potvrdit ? {...volby, ocakavam: undefined} : volby);
  if (o.potvrdenie) {
    if (!await spytajSa(o.sprava)) return o;
    o = await povel(id, akcia, hodnota, {...volby, potvrdenie: o.potvrdenie});
  }
  if (!o.ok) povedz(o.sprava || "Nepodarilo sa. Skúste to, prosím, znova.", true);
  else if (oznam) povedz(o.sprava);
  return o;
}

// ------------------------------------------------------------ rutiny
const svietiSlovom = (p, s) => s.zapnuty ? (p.mnozne ? "svietia" : "svieti") + (s.hodnota == null ? "" : " na " + Math.round(s.hodnota) + " %") : p.mnozne ? "nesvietia" : "nesvieti";
/* Čo je v dome inak než v snímke `pred`. Vety hovoria o skutočnom stave, nie o tom, čo mala rutina urobiť. */
export function zmeny(pred) {
  const von = [];
  for (const i of dom.popis.izby) for (const id of i.prvky) {
    const p = prvok(id), a = pred.stavy[id], s = stav(id);
    if (!a || !s.dostupny) continue;
    if (p.druh === "svetlo") { if (svietiSlovom(p, a) !== svietiSlovom(p, s)) von.push(p.nazov + " " + i.kde + " " + svietiSlovom(p, s)); }
    else if (p.druh === "kurenie") { if (a.hodnota !== s.hodnota && s.hodnota != null) von.push("kúrenie " + i.kde + " na " + stupne(s.hodnota)); }
    else if (p.druh === "televizor") { if (a.zapnuty !== s.zapnuty) von.push("televízor je " + (s.zapnuty ? "zapnutý" : "vypnutý")); }
    else if (p.druh === "spotrebic" && a.zapnuty !== s.zapnuty) von.push(p.nazov + ": " + (s.zapnuty ? "zapnuté" : "vypnuté"));
  }
  for (const id of dom.popis.rezimy) if (pred.stavy[id] && pred.stavy[id].zapnuty !== stav(id).zapnuty) von.push(prvok(id).nazov + ": " + (stav(id).zapnuty ? "zapnuté" : "vypnuté"));
  if (dom.stena.hudba && pred.hudba !== !!dom.stena.hudba.zapnuty) von.push(dom.stena.hudba.zapnuty ? "hudba hrá" : "hudba nehrá");
  return von;
}
const MINUTA = 60000, spustene = new Map();  // rutina → kedy prebehla
// Dom vie aj o rutine spustenej hlasom alebo z iného telefónu.
const nedavno = id => !!stav(id).nedavno || Date.now() - (spustene.get(id) || 0) < MINUTA;
const VZDY = new Set(["stisit", "hudba_stop"]);  // ticho sa dá žiadať, koľkokrát človek chce
/* Hneď po ťuknutí je vidno, že sa spúšťa, a do dvoch sekúnd, čo sa naozaj zmenilo. Kto ju do minúty stlačí znova, toho sa aplikácia opýta, aby nebežala omylom dvakrát. */
async function spustiRutinu(id) {
  const p = prvok(id);
  if (stav(id).caka) return;
  // Pri rutine, ktorá si vždy pýta potvrdenie, sa opýta server. Pri ostatných sa pýta aplikácia a serveru povie, že odpoveď už má.
  const znova = nedavno(id) && !p.potvrdit && !VZDY.has(id);
  if (znova && !await spytajSa(p.nazov + " – prebehla pred chvíľou. Spustiť ju znova?")) return;
  const pred = {stavy: JSON.parse(JSON.stringify(dom.stavy)), hudba: !!dom.stena.hudba?.zapnuty};
  povedz(p.nazov + ": spúšťam…");
  const o = await vykonaj(id, "spusti", null, {...(p.potvrdit ? {potvrdit: p.potvrdit} : {}), ...(znova ? {znova: "1"} : {})});
  if (!o.ok) return void (o.potvrdenie && povedz(""));
  spustene.set(id, Date.now());
  obnovVsetko();
  setTimeout(obnovVsetko, MINUTA + 500);
  let povedane = o.sprava?.startsWith(p.nazov + ": ") ? o.sprava : "";  // novší server povie výsledok sám, aplikácia ho už len doplní
  if (povedane) povedz(povedane);
  for (let i = 0; i < 28; i++) {  // pomalšie zariadenia sa ozvú neskôr, preto sa veta ešte doplní
    await new Promise(r => setTimeout(r, 250));
    const z = zmeny(pred), veta = p.nazov + ": " + (z.length ? z.slice(0, 3).join(", ") + (z.length > 3 ? " a ďalšie " + (z.length - 3) : "") : "rutina prebehla, v byte sa zatiaľ nič nezmenilo") + ".";
    if (veta !== povedane && (z.length || i === 2 && !povedane)) povedz(povedane = veta);
  }
}

// ------------------------------------------------------------ stavebné kamene
const obnovy = new Set();
export const sleduj = (el, f) => { obnovy.add(f); f(); return el; };

// `naisto`: stav sa ukáže, až keď ho potvrdí dom. O zámku sa nesmie ani na chvíľu tvrdiť niečo, čo ešte neplatí.
function prepinac(id, {nazov, popis, obrazok, stavSlovom, naisto} = {}) {
  const p = prvok(id), napis = h("span.d-stav");
  const tl = h("button.d-hlavne", {type: "button", role: "switch", onclick: () => {
    const s = stav(id);
    if (tl.getAttribute("aria-disabled") !== "true") vykonaj(id, s.zapnuty ? "vypni" : "zapni", null, {...(naisto ? {} : {ocakavam: {zapnuty: !s.zapnuty}}), potvrdit: p.potvrdit});
  }}, ikona(obrazok || p.ikona || "zariadenie"), h("span.d-text", {}, h("span.d-nazov", {}, nazov || p.kratko || p.nazov), napis, popis && h("span.d-popis", {}, popis)));
  const el = h("div.dlazdica", {}, tl);
  return sleduj(el, () => {
    const s = stav(id), ide = s.dostupny && dom.ide;
    aria(tl, "checked", s.zapnuty);
    znak(tl, "aria-disabled", !ide);
    znak(el, "data-zap", s.zapnuty ? "" : null);
    znak(el, "data-caka", s.caka ? "" : null);
    text(napis, !s.dostupny ? (p.smie ? "nedostupné" : "len na pozretie") : stavSlovom ? stavSlovom(s) : s.zapnuty ? "zapnuté" : "vypnuté");
  });
}

function posuvnik(id, akcia, {nazov, min, max, krok, percenta, viditelny = () => true}) {
  let drzi = 0;
  const hodnota = h("output"), pole = h("input", {type: "range", min, max, step: krok, "aria-label": nazov});
  const ukaz = n => { text(hodnota, n == null ? "" : Math.round(percenta(n)) + " %"); pole.style.setProperty("--n", (n == null ? 0 : (n - min) / (max - min)) * 100 + "%"); };
  pole.addEventListener("input", () => { drzi = Date.now() + 4000; ukaz(+pole.value); });
  pole.addEventListener("change", async () => {
    const n = +pole.value;
    drzi = Date.now() + 25000;
    // Jas svetlo aj zapne. Hlasitosť ani poloha rolety o zapnutí nehovoria, to povie až dom.
    await vykonaj(id, akcia, n, {ocakavam: akcia === "jas" ? {zapnuty: true, hodnota: n} : {hodnota: n}});
    drzi = 0;
  });
  const el = h("div.posuvnik", {}, pole, hodnota);
  return sleduj(el, () => {
    const s = stav(id);
    skry(el, !viditelny(s));
    pole.disabled = !s.dostupny || !dom.ide;
    if (Date.now() < drzi) return;
    if (s.hodnota != null && +pole.value !== s.hodnota) pole.value = s.hodnota;
    ukaz(s.hodnota);
  });
}

// Karta bez prepínača: názov, stav slovom a pod ním ovládanie.
function karta(id, obrazok, slovom, ...casti) {
  const p = prvok(id), napis = h("span.d-stav");
  const el = h("div.dlazdica", {}, h("div.d-hlavne", {}, ikona(p.ikona || obrazok), h("span.d-text", {}, h("span.d-nazov", {}, p.kratko || p.nazov), napis)), casti);
  return sleduj(el, () => {
    const s = stav(id);
    text(napis, s.dostupny ? slovom(s) : "nedostupné");
    znak(el, "data-zap", s.zapnuty ? "" : null);
    znak(el, "data-caka", s.caka ? "" : null);
  });
}

const tlacidlo = (napis, akcia, {trieda = "", obrazok, popis} = {}) =>
  h("button.tl" + trieda, {type: "button", onclick: akcia, "aria-label": popis}, obrazok && ikona(obrazok), napis);

function skupina(nadpis, obsah, vpravo) {
  return h("section.skupina", {}, h("div.sk-hlava", {}, h("h3", {}, nadpis), vpravo), obsah);
}

function svetlo(id) {
  const p = prvok(id);
  const el = prepinac(id, {obrazok: "ziarovka",
    stavSlovom: s => svietiSlovom(p, s)});
  el.classList.add("svetlo");
  if (p.jas) el.append(posuvnik(id, "jas", {nazov: "Jas – " + p.nazov, min: 1, max: 100, krok: 1, percenta: n => n, viditelny: s => s.zapnuty && s.hodnota != null}));
  if (p.farby) {
    const {biele, farby} = dom.popis.odtiene;
    const volby = [...biele, ...farby].map(o => h("button.odtien", {type: "button", "aria-label": o.nazov, title: o.nazov, data: {odtien: o.id},
      onclick: () => vykonaj(id, "odtien", o.id, {ocakavam: {zapnuty: true, odtien: o.id}})}));
    const rad = h("div.odtiene", {role: "group", "aria-label": "Farba – " + p.nazov}, volby);
    const ukaz = h("button.farba", {type: "button", "aria-expanded": "false", onclick: () => { aria(ukaz, "expanded", ukaz.getAttribute("aria-expanded") !== "true"); obnovVsetko(); }}, "Farba svetla");
    el.append(ukaz, sleduj(rad, () => {
      const s = stav(id);
      skry(ukaz, !s.zapnuty || !s.odtien_ide);
      skry(rad, ukaz.hidden || ukaz.getAttribute("aria-expanded") !== "true");
      volby.forEach(v => { aria(v, "pressed", v.dataset.odtien === s.odtien); v.disabled = !s.dostupny || !dom.ide; });
    }));
  }
  return el;
}

// Rozsah hlasitosti posiela server. Do 1 je to podiel, väčší rozsah sú percentá.
function hlasitost(id) {
  const {nazov, min = 0, max = .6, krok = .01} = prvok(id);
  return posuvnik(id, "hlasitost", {nazov: "Hlasitosť – " + nazov, min, max, krok, percenta: n => max > 1 ? n : n * 100, viditelny: s => s.dostupny && s.hodnota != null});
}
function moznosti(id) {
  const p = prvok(id);
  return h("div.volby", {role: "radiogroup", "aria-label": p.nazov}, (p.moznosti || []).map(m => {
    const tl = h("button.volba", {type: "button", role: "radio", onclick: () => vykonaj(id, "vyber", m, {ocakavam: {volba: m}})}, velke(m));
    return sleduj(tl, () => { aria(tl, "checked", stav(id).volba === m); tl.disabled = !stav(id).dostupny || !dom.ide; });
  }));
}
function roleta(id) {
  const {nazov, mnozne} = prvok(id), slovom = mnozne ? ["otvorené", "zatvorené"] : ["otvorená", "zatvorená"];
  const tl = (napis, akcia) => {
    const t = tlacidlo(napis, () => vykonaj(id, akcia, null, {potvrdit: prvok(id).potvrdit}), {trieda: ".male", popis: napis + " – " + nazov});
    return sleduj(t, () => { t.disabled = !stav(id).dostupny || !dom.ide; });
  };
  return karta(id, "roleta", s => s.popis || slovom[s.zapnuty ? 0 : 1], h("div.rad", {}, tl("Otvoriť", "zapni"), tl("Zastaviť", "zastav"), tl("Zavrieť", "vypni")),
    posuvnik(id, "poloha", {nazov: "Poloha – " + nazov, min: 0, max: 100, krok: 5, percenta: n => n, viditelny: s => s.dostupny && s.hodnota != null}));
}
function ukon(id) {
  const p = prvok(id), ako = h("small"), tl = h("button.scena", {type: "button", onclick: () => vykonaj(id, "spusti", null, {oznam: true, potvrdit: p.potvrdit})}, ikona(p.ikona || "rutiny"), h("span", {}, p.nazov, ako));
  return sleduj(tl, () => { const s = stav(id); text(ako, s.dostupny ? s.popis : "nedostupné"); tl.disabled = !s.dostupny || !dom.ide; znak(tl, "data-caka", s.caka ? "" : null); });
}

function teplomer(id, izba) {
  const p = prvok(id), teplo = h("strong.t-teraz"), ciel = h("output"), popis = h("span.d-popis");
  let chcem = null, casovac = 0;
  const zmen = smer => {
    const s = stav(id);
    if (!s.dostupny || !dom.ide) return;
    const n = chcem ?? s.hodnota, k = p.krok;
    let nove = k === 1 && !Number.isInteger(n) ? (smer > 0 ? Math.ceil(n) : Math.floor(n)) : n + smer * k;
    chcem = Math.min(p.max, Math.max(p.min, nove));
    clearTimeout(casovac);
    // Rýchle ťuknutia sa spoja do jedného povelu s konečnou hodnotou.
    casovac = setTimeout(async () => { const c = chcem; await vykonaj(id, "teplota", c, {ocakavam: {hodnota: c}}); if (chcem === c) { chcem = null; obnovVsetko(); } }, 900);
    obnovVsetko();
  };
  const menej = h("button.krok", {type: "button", onclick: () => zmen(-1)}, ikona("minus")), viac = h("button.krok", {type: "button", onclick: () => zmen(1)}, ikona("plus"));
  const el = h("div.dlazdica.teplomer", {}, h("div.t-izba", {}, h("span.d-nazov", {}, izba.nazov), teplo, popis),
    p.smie && h("div.t-ciel", {}, menej, h("span", {}, h("small", {}, "chcete"), ciel), viac));  // kto kúrenie meniť nesmie, vidí len teplotu
  return sleduj(el, () => {
    const s = stav(id), n = chcem ?? s.hodnota;
    text(teplo, stupne(dom.stavy[izba.id]?.teplota));
    znak(teplo, "data-stare", dom.stavy[izba.id]?.kedy ? "" : null);
    text(ciel, s.dostupny || chcem != null ? stupne(n) : "–");
    text(popis, p.smie && !s.dostupny ? "termostat neodpovedá" : [dom.stena.kurenie?.izby?.[izba.id], merane(dom.stavy[izba.id]?.kedy, teraz())].filter(Boolean).join(", "));
    znak(el, "data-caka", s.caka || chcem != null ? "" : null);
    menej.disabled = !s.dostupny || !dom.ide || n <= p.min;
    viac.disabled = !s.dostupny || !dom.ide || n >= p.max;
    menej.setAttribute("aria-label", "Chladnejšie – " + izba.nazov);
    viac.setAttribute("aria-label", "Teplejšie – " + izba.nazov);
  });
}

const svetlaIzby = izba => izba.prvky.filter(id => prvok(id).druh === "svetlo");
// Dieťa alebo hosť kúrenie nemení a server im o ňom nič nepovie. To nie je porucha.
export const smieKurit = () => Object.values(dom.popis.prvky).some(p => p.druh === "kurenie" && p.smie);
const kurenieIzby = izba => izba.prvky.find(id => prvok(id).druh === "kurenie");

function zhasni(kluc, izby, napis) {
  const tl = tlacidlo(napis, () => vykonaj(kluc, "vypni", null, {potvrdit: true}), {trieda: ".male"});
  return sleduj(tl, () => { skry(tl, !izby.some(i => svetlaIzby(i).some(id => stav(id).zapnuty))); tl.disabled = !dom.ide; });
}

export function volba(nazov, moznosti, zvolena, zmena) {
  const tlacidla = moznosti.map(m => h("button.volba", {type: "button", role: "radio", data: {id: m.id}, onclick: () => { zmena(m.id); oznac(); }}, m.nazov));
  const el = h("div.volby", {role: "radiogroup", "aria-label": nazov}, tlacidla);
  const oznac = () => tlacidla.forEach(t => aria(t, "checked", t.dataset.id === zvolena()));
  oznac();
  return el;
}

async function prepniDomacnost(d) {
  if (d.zvolena) return zavri();
  const o = await posliFormular("/domacnost", {domacnost: d.id}).catch(() => null);
  if (!o?.ok) return povedz("Domácnosť sa neprepla. Skúste to, prosím, znova.", true);
  zabudni();
  location.replace("/app/" + location.search);
}
const vyberDomacnosti = () => h("div.volby", {role: "radiogroup", "aria-label": "Domácnosť"}, dom.popis.domacnosti.map(d => d.uzol
  ? h("a.volba", {href: d.uzol}, d.nazov)
  : h("button.volba", {type: "button", role: "radio", "aria-checked": String(d.zvolena), onclick: () => prepniDomacnost(d)}, d.nazov)));

// ------------------------------------------------------------ obsahy
export const zariadenie = {cast: () => null, prve: () => false};  // aplikácia na ploche a upozornenia, doplní ich zariadenie.js
export const OBSAH = {
  svetla() {
    const izby = dom.popis.izby.filter(i => svetlaIzby(i).length);
    return {nadpis: "Svetlá", obrazok: "ziarovka", vpravo: dom.popis.zhasnut && zhasni(dom.popis.zhasnut, izby, "Zhasnúť všetko"),
      deti: [h("div.stlpce", {}, izby.map(i => skupina(i.nazov, h("div.pod-sebou", {}, svetlaIzby(i).map(id => svetlo(id))))))]};
  },
  teplo() {
    const izby = dom.popis.izby.filter(kurenieIzby), {akcie = [], strazit, uteraky} = dom.popis.kurenie, veta = h("p.p-veta");
    const ine = dom.popis.izby.filter(i => !kurenieIzby(i) && "teplota" in (dom.stavy[i.id] || {}));
    const deti = [sleduj(veta, () => {
      const k = dom.stena.kurenie;
      text(veta, k ? [k.veta, k.pauza].filter(Boolean).join(" ") : "kurenie" in dom.stena && smieKurit() ? "Stav kúrenia teraz nepoznáme." : "");
      skry(veta, !veta.textContent);
    }),
      h("div.mriezka.siroka", {}, izby.map(i => teplomer(kurenieIzby(i), i)))];
    if (akcie.length) deti.push(skupina("Celý byt naraz", h("div.rad", {}, akcie.map(id => {
      const tl = tlacidlo(prvok(id).kratko || prvok(id).nazov, () => vykonaj(id, "spusti", null, {oznam: true}));
      return sleduj(tl, () => { tl.disabled = !stav(id).dostupny || !dom.ide; });
    }))));
    if (ine.length) deti.push(skupina("Ostatné miestnosti", h("div.mriezka.uzka", {}, ine.map(i => {
      const t = h("strong"), kedy = h("small"), el = h("div.udaj", {}, h("span", {}, i.nazov, kedy), t);
      return sleduj(el, () => { const s = dom.stavy[i.id] || {}; text(t, stupne(s.teplota)); znak(t, "data-stare", s.kedy ? "" : null); text(kedy, merane(s.kedy, teraz())); });
    }))));
    if (uteraky) deti.push(skupina("Ohrievanie uterákov", moznosti(uteraky)));
    if (strazit) deti.push(h("div.mriezka", {}, prepinac(strazit, {obrazok: "teplota", popis: prvok(strazit).popis})));
    return {nadpis: "Teplo", obrazok: "teplota", deti};
  },
  hudba() {
    const {kde, co, stanice = [], hlasitost = [5, 60]} = dom.popis.hudba, volby = {kde: kde[0].id, co: co[0].id};
    const cinnost = h("p.p-veta"), poznamka = h("p.poznamka"), sila = h("output.sila"), dovod = h("p.poznamka", {role: "status"});
    const krok = (kluc, obrazok, popis) => {
      const tl = h("button.krok", {type: "button", "aria-label": popis, onclick: () => vykonaj("hudba", (dom.stena.hudba.radio_miesto ? "radio_" : "") + kluc)}, ikona(obrazok));
      return sleduj(tl, () => { tl.disabled = !dom.ide || dom.stena.hudba?.[kluc] == null; });
    };
    const dalsia = tlacidlo("Ďalšia", () => vykonaj("hudba", "dalsia", null, {oznam: true}), {obrazok: "vpred"});
    const stop = tlacidlo("Zastaviť", () => vykonaj("hudba_stop", "spusti", null, {oznam: true}), {obrazok: "stop"});
    const pust = tlacidlo("Pustiť", () => vykonaj("hudba", "pust", Math.min(Math.max(20, hlasitost[0]), hlasitost[1]), {kde: volby.kde, co: volby.co, oznam: true}), {trieda: ".hlavne", obrazok: "prehrat"});
    const hra = h("div.hra", {}, krok("tichsie", "minus", "Tichšie"), sila, krok("hlasnejsie", "plus", "Hlasnejšie"), dalsia, stop);
    const ovladace = sleduj(h("div"), () => {
      const s = dom.stena.hudba, radio = stanice.some(x => x.id === volby.co) && s?.radio_zakaz?.[volby.kde];
      text(cinnost, s ? s.text : "Stav hudby teraz nepoznáme.");
      text(sila, s?.hodnota == null ? "" : s.hodnota + " %");
      text(poznamka, s?.vecer || s?.poznamka || "");
      text(dovod, s?.zakaz || radio || "");
      skry(hra, !(s?.zapnuty || s?.neznamy));
      skry(poznamka, !poznamka.textContent);
      dalsia.disabled = !dom.ide || !s?.dalsia;
      stop.disabled = !dom.ide || !stav("hudba_stop").dostupny;
      pust.disabled = !dom.ide || !!(s?.zakaz || radio);
    });
    const vyber = kluc => id => { volby[kluc] = id; obnovVsetko(); };
    return {nadpis: "Hudba", obrazok: "hudba", deti: [cinnost, hra, poznamka, ovladace,
      skupina("Kde", volba("Kde má hrať", kde, () => volby.kde, vyber("kde"))),
      skupina("Čo", h("div", {}, volba("Hudba", co, () => volby.co, vyber("co")), stanice.length ? volba("Rádio", stanice, () => volby.co, vyber("co")) : null)),
      h("div.rad", {}, pust, dovod)]};
  },
  televizor() {
    const {klavesy, aplikacie = []} = dom.popis.televizor, veta = h("p.p-veta"), KRIZ = ["hore", "vlavo", "ok", "vpravo", "dolu"];
    const ZNAK = {tichsie: "minus", hlasnejsie: "plus"};
    const klaves = k => {
      if (!klavesy[k]) return null;  // iný televízor nemusí mať všetky
      const {nazov, znak: z} = klavesy[k], obrazok = ZNAK[k] || (document.getElementById("i-" + z) ? z : "");
      const tl = h("button.klaves", {type: "button", data: {k}, "aria-label": nazov, onclick: () => vykonaj("televizor", "klaves", k)}, obrazok ? ikona(obrazok) : z);
      return sleduj(tl, () => { tl.disabled = !dom.ide || !stav("televizor").zapnuty || stav("televizor").skusa_sa; });
    };
    const ovladac = h("div.ovladac", {}, h("div.kriz", {role: "group", "aria-label": "Smerové tlačidlá"}, KRIZ.map(klaves)),
      h("div.stlpec", {role: "group", "aria-label": "Hlasitosť"}, ["hlasnejsie", "stlmit", "tichsie"].map(klaves)),
      h("div.stlpec", {role: "group", "aria-label": "Program"}, ["program_dalej", "domov", "program_spat"].map(klaves)),
      h("div.stlpec.prehravanie", {role: "group", "aria-label": "Prehrávanie"}, ["vpred", "prehrat", "vzad"].map(klaves)), h("div.stlpec", {}, klaves("spat")));
    const spinac = prepinac("televizor", {obrazok: "televizor", nazov: "Televízor", stavSlovom: s => s.zapnuty ? "zapnutý" : "vypnutý"});
    return {nadpis: "Televízor", obrazok: "televizor", deti: [
      sleduj(veta, () => { const s = stav("televizor"); text(veta, s.skusa_sa ? "Televízor sa práve skúša, o chvíľu bude zase váš." : s.zapnuty ? "" : "Tlačidlá ožijú, keď je televízor zapnutý. Aplikácia ho zapne sama."); skry(veta, !veta.textContent); }),
      h("div.mriezka", {}, spinac), ovladac,
      aplikacie.length > 0 && skupina("Pustiť", h("div.rad", {}, aplikacie.map(a => {
        const tl = tlacidlo(a.nazov, () => vykonaj("televizor", "aplikacia", a.id, {oznam: true}));
        return sleduj(tl, () => { tl.disabled = !dom.ide || stav("televizor").skusa_sa; });
      })))]};
  },
  rutiny() {
    const akcie = dom.popis.akcie.filter(id => id !== "hudba_stop");
    return {nadpis: "Rutiny", obrazok: "rutiny", deti: [
      h("div.mriezka", {}, akcie.map(id => {
        const p = prvok(id), ako = h("small"), tl = h("button.scena", {type: "button", onclick: () => spustiRutinu(id)}, ikona(p.ikona || "rutiny"), h("span", {}, p.nazov, ako));
        return sleduj(tl, () => {
          const {caka, dostupny} = stav(id);
          tl.disabled = !dostupny || !dom.ide;
          znak(tl, "data-caka", caka ? "" : null);
          znak(tl, "data-hotovo", nedavno(id) ? "" : null);
          text(ako, caka ? "spúšťam…" : nedavno(id) ? "prebehla pred chvíľou" : "");
        });
      })),
      dom.popis.rezimy.length > 0 && skupina("Režimy", h("div.mriezka", {}, dom.popis.rezimy.map(id => prepinac(id, {obrazok: {tichy: "stisit", nerusit: "zvoncek", dovolenka: "odchod", zajtra_volno: "kalendar", zhasinanie: "ziarovka", plynula: "kardea"}[id] || "nastavenia", popis: prvok(id).popis}))))]};
  },
  izba(id) {
    const i = dom.popis.izby.find(x => x.id === id), svetla = svetlaIzby(i), teplo = kurenieIzby(i), deti = [], druhu = d => i.prvky.filter(x => prvok(x).druh === d);
    const veta = h("p.p-veta"), pridaj = (nadpis, el) => { if (el.length) deti.push(skupina(nadpis, h("div.mriezka", {}, el))); };
    deti.push(sleduj(veta, () => { const s = dom.stavy[id] || {}; text(veta, velke([s.popis, merane(s.kedy, teraz())].filter(Boolean).join(", "))); skry(veta, !veta.textContent); }));
    if (svetla.length) deti.push(skupina("Svetlá", h("div.mriezka", {}, svetla.map(x => svetlo(x))), svetla.length > 1 && i.zhasnut ? zhasni(i.zhasnut, [i], "Zhasnúť") : null));
    pridaj("Rolety a závesy", druhu("roleta").map(roleta));
    if (teplo) deti.push(skupina("Teplo", h("div.mriezka.siroka", {}, teplomer(teplo, i))));
    else if (i.poznamka) deti.push(h("p.poznamka", {}, i.poznamka));
    pridaj("Zámky", druhu("zamok").map(x => prepinac(x, {obrazok: "zamok", naisto: true, stavSlovom: s => s.popis || (s.zapnuty ? "zamknuté" : "odomknuté")})));
    pridaj("Spotrebiče", druhu("spotrebic").map(x => prepinac(x)));
    pridaj("Nastavenie", druhu("vyber").map(x => karta(x, "nastavenia", s => s.popis || s.volba || "", moznosti(x))));
    pridaj("Úkony", druhu("akcia").map(ukon));
    // Hlavný televízor má celý ovládač, ostatné len vypínač a hlasitosť.
    if (dom.popis.televizor && i.prvky.includes("televizor")) deti.push(h("div.rad", {}, tlacidlo("Ovládať televízor", () => otvor("televizor"), {obrazok: "televizor"})));
    pridaj("Televízor", druhu("televizor").filter(x => !dom.popis.televizor || x !== "televizor").map(x => {
      const el = prepinac(x, {obrazok: "televizor", stavSlovom: s => s.zapnuty ? "zapnutý" : "vypnutý"});
      if (prvok(x).max) el.append(hlasitost(x));
      return el;
    }));
    pridaj("Reproduktory", druhu("zvuk").map(x => karta(x, "reproduktor", s => s.zapnuty ? s.popis || "hrá" : "ticho", hlasitost(x))));
    if (stranka("/miestnosti")) deti.push(h("div.rad", {}, h("a.tl", {href: "/miestnosti/" + id}, ikona("zariadenie"), "Všetko v miestnosti")));
    return {nadpis: i.nazov, obrazok: i.ikona || "domov", deti};
  },
  den() {
    const obsah = h("div.dni");
    const naposledy = {podpis: ""};
    return {nadpis: "Čo nás čaká", obrazok: "kalendar", deti: [sleduj(obsah, () => {
      const dnes = datum(teraz()), {pocasie, budik} = dom.stena, plan = (dom.stena.plan || []).filter(u => !u.osobne || document.documentElement.dataset.forma !== "stena"), podpis = JSON.stringify([dnes, plan, pocasie, budik]);
      if (podpis === naposledy.podpis) return;
      naposledy.podpis = podpis;
      const zajtra = datum(new Date(+teraz() + 864e5));
      obsah.replaceChildren(...[[dnes, "Dnes", pocasie?.dnes], [zajtra, "Zajtra", pocasie?.zajtra]].map(([den, nadpis, pocas]) => {
        // Udalosť cez viac dní patrí do každého z nich, celodenná končí pred polnocou.
        const moje = plan.filter(u => datum(u.od) <= den && datum(new Date(+new Date(u.do) - 1000)) >= den);
        const riadky = moje.map(u => h("li", {}, h("strong", {}, u.cely || datum(u.od) < den ? "celý deň" : hodiny(u.od)), h("span", {}, u.nazov)));
        if (budik?.kedy && datum(budik.kedy) === den) riadky.push(h("li", {}, h("strong", {}, hodiny(budik.kedy)), h("span", {}, "Budík")));
        return h("section.skupina", {}, h("div.sk-hlava", {}, h("h3", {}, nadpis + ", " + denSlovom(new Date(den + "T12:00:00"))), pocas && h("span.d-pocasie", {}, ikona(pocas.ikona),
          stupne(pocas.min, 0) + " až " + stupne(pocas.max, 0) + ", " + pocas.text)), riadky.length ? h("ul.plan", {}, riadky) : h("p.poznamka", {}, "Nič naplánované."));
      }), budik ? h("p.poznamka", {}, budik.veta) : "");
    }), h("div.rad", {}, dom.popis.budik && tlacidlo("Nastaviť budík", () => otvor("budik"), {obrazok: "budik"}))]};
  },
  pozor() {
    const ziadne = h("p.poznamka", {}, "Doma je všetko v poriadku.");
    const riadok = u => h("li", {data: {kriticke: u.kriticke ? "" : null, pocka: u.pocka ? "" : null}}, ikona(u.ikona || "pozor"), h("span", {}, u.text), h("span.pz-tlacidla", {},
      u.odpovede?.length ? u.odpovede.map(([k, n]) => tlacidlo(n, () => vykonaj(u.prvok, k, null, {oznam: true}), {trieda: ".male"}))
        : u.prvok ? tlacidlo("Zhasnúť", () => vykonaj(u.prvok, "vypni", null, {ocakavam: {zapnuty: false}}), {trieda: ".male"})
        : u.kam && stranka(u.kam) ? h("a.tl.male", {href: u.kam}, "Pozrieť") : null));
    const cast = (nadpis, vyber) => {
      const el = h("ul.pozor-zoznam"), cela = skupina(nadpis, el);
      return sleduj(cela, () => { const moje = (dom.stena.pozor || []).filter(vyber); skry(cela, !moje.length); zoznam(el, moje, riadok); });
    };
    return {nadpis: "Čo chce pozornosť", obrazok: "pozor", deti: [sleduj(ziadne, () => skry(ziadne, dom.stena.pozor?.length)), cast("Dnes", u => !u.pocka), cast("Na neskôr", u => u.pocka)]};
  },
  merace,
  nakup() {
    const pole = h("input.n-pole", {type: "text", maxlength: 80, placeholder: "Čo treba kúpiť", "aria-label": "Čo treba kúpiť", autocomplete: "off", enterkeyhint: "done"});
    const el = h("ul.n-zoznam"), prazdny = h("p.poznamka", {}, "Zoznam je prázdny."), kupene = new Map();  // čo človek práve odškrtol, dá sa ešte vrátiť
    const posli = async polia => { const o = await vybav("/app/nakup", polia); if (!o.ok) povedz(o.sprava, true); return o.ok; };
    const form = h("form.n-pridat", {onsubmit: async u => {
      u.preventDefault();
      const text = pole.value.trim();
      if (!text) return pole.focus();
      pole.disabled = true;
      if (await posli({akcia: "pridaj", text})) pole.value = "";
      pole.disabled = false;
      pole.focus();
    }}, pole, h("button.tl.hlavne", {}, ikona("plus"), "Pridať"));
    const prepni = async x => {
      const spat = kupene.has(x.id);
      if (spat) kupene.delete(x.id); else kupene.set(x.id, x);
      obnovVsetko();
      if (!await posli({akcia: spat ? "spat" : "kupene", id: x.id})) { if (spat) kupene.set(x.id, x); else kupene.delete(x.id); obnovVsetko(); }
    };
    return {nadpis: "Nákup", obrazok: "kosik", deti: [form, prazdny, sleduj(el, () => {
      const treba = dom.stena.nakup || [], vsetko = [...treba.filter(x => !kupene.has(x.id)).map(x => [x, false]), ...[...kupene.values()].map(x => [x, true])];
      skry(prazdny, vsetko.length);
      zoznam(el, vsetko, ([x, hotove]) => h("li", {}, h("button.n-polozka", {type: "button", role: "checkbox", "aria-checked": String(hotove), onclick: () => prepni(x)}, h("i", {"aria-hidden": "true"}, ikona("fajka")), h("span", {}, x.text))));
    })]};
  },
  otvorene() {
    const el = h("ul.pozor-zoznam"), ziadne = h("p.poznamka", {}, "O nijakých otvorených dverách ani oknách nevieme.");
    const alarm = h("p.p-veta");
    return {nadpis: "Dvere, okná a alarm", obrazok: "dvere", deti: [sleduj(alarm, () => {
      text(alarm, {zapnuty: "Alarm je zapnutý.", vypnuty: "Alarm je vypnutý.", poplach: "Alarm hlási poplach."}[dom.stena.alarm] || "Stav alarmu teraz nepoznáme.");
    }), ziadne, sleduj(el, () => {
      const {otvorene = []} = dom.stena;
      skry(ziadne, otvorene.length);
      zoznam(el, otvorene, o => h("li", {}, ikona("dvere"), h("span", {}, o.nazov + (o.od ? ", od " + hodiny(o.od) : ""))));
    })]};
  },
  domacnosti: () => ({nadpis: "Domácnosti", obrazok: "domov", deti: [vyberDomacnosti()]}),
  domacnost() {
    const {relacia, domacnosti, domacnost, stranky} = dom.popis, deti = [], tu = zariadenie.cast(), telefon = tu && skupina(document.documentElement.dataset.forma === "stena" ? "Tento tablet" : "Tento telefón", tu);
    if (telefon && zariadenie.prve()) deti.push(telefon);
    if (domacnosti.length > 1) deti.push(skupina("Prepnúť domácnosť", vyberDomacnosti()));
    for (const s of stranky) deti.push(skupina(s.nadpis || "Celý dom", h("div.mriezka", {}, s.stranky.map(x => x.cesta === "/kamery" && dom.popis.kamery
      ? h("button.scena.odkaz", {type: "button", onclick: () => otvor("kamery")}, ikona(x.ikona), h("span", {}, x.nazov))
      : h("a.scena.odkaz", {href: x.cesta}, ikona(x.ikona), h("span", {}, x.nazov, x.popis && h("small", {}, x.popis)))))));
    if (telefon && !zariadenie.prve()) deti.push(telefon);
    deti.push(skupina("Táto obrazovka", h("div.pod-sebou", {}, volba("Vzhľad", [{id: "auto", nazov: "Podľa veľkosti"}, {id: "stena", nazov: "Tablet na stene"}, {id: "telefon", nazov: "Telefón"}],
      () => localStorage.getItem("app-forma") || "auto", id => { localStorage.setItem("app-forma", id); dispatchEvent(new Event("app-forma")); }),
      h("div.rad", {}, h("span.poznamka", {}, (dom.popis.spolocny?.tablet ? "Spoločný tablet: " : "Prihlásený účet: ") + (relacia.meno || "bez mena") + (relacia.spravca ? ", správca" : "") + "."),
        !dom.popis.spolocny?.tablet && tlacidlo("Odhlásiť", async () => { await zariadenie.utichni(); await odhlas().catch(() => povedz("Zariadenie sa neodhlásilo. Skúste to, prosím, znova alebo požiadajte správcu domácnosti.", true)); }, {trieda: ".male"})))));
    return {nadpis: domacnost.nazov || "Domácnosť", obrazok: "domov", deti};
  },
};
export const stranka = cesta => dom.popis.stranky.some(s => s.stranky.some(x => x.cesta === cesta || cesta.startsWith(x.cesta + "/")));

// ------------------------------------------------------------ panel
const nazov = h("h2", {id: "panel-nazov"}), znacka = ikona("domov", "p-ikona"), nastroje = h("div.p-nastroje"), telo = h("div.p-telo", {tabIndex: -1}), pata = h("div.p-pata", {hidden: true});
const panel = h("dialog.panel", {"aria-labelledby": "panel-nazov"}, h("header.p-hlava", {}, znacka, nazov, nastroje,
  h("button.zavriet", {type: "button", "aria-label": "Zavrieť", onclick: () => zavri()}, ikona("krizik"))), telo, pata);
let otvoreny = null, casovac = 0, necinnost = NECINNOST;

function obnovVsetko() { if (otvoreny) for (const f of [...obnovy]) f(); }
export function odpocet() { clearTimeout(casovac); if (otvoreny && document.documentElement.dataset.forma === "stena") casovac = setTimeout(zavri, necinnost); }

export function otvor(co, parameter) {
  obnovy.clear();
  otvoreny = null;
  const o = OBSAH[co](parameter);
  vymenIkonu(znacka, o.obrazok);
  text(nazov, o.nadpis);
  nastroje.replaceChildren(...(o.vpravo ? [o.vpravo] : []));
  telo.replaceChildren(...o.deti.filter(Boolean));
  pata.replaceChildren(...(o.pata ? [o.pata] : []));
  skry(pata, !o.pata);
  necinnost = o.necinnost || NECINNOST;
  panel.dataset.co = co;
  otvoreny = [co, parameter];
  if (!panel.open) panel.showModal();
  telo.scrollTop = 0;
  odpocet();
  o.potom?.();
}
export function zavri() { if (panel.open) panel.close(); }
export const jeOtvoreny = () => panel.open || otazka.open;

panel.addEventListener("close", () => { if (panel.open) return; otvoreny = null; obnovy.clear(); clearTimeout(casovac); telo.replaceChildren(); pata.replaceChildren(); });
// Klávesnica zakryje spodok obrazovky. Panel sa o ňu skráti, aby bolo naraz vidno písané aj odpoveď.
const okno = globalThis.visualViewport;
okno?.addEventListener("resize", () => {
  const zakryte = document.documentElement.clientHeight - okno.height * okno.scale;
  document.documentElement.style.setProperty("--klavesnica", (zakryte > 80 ? Math.round(zakryte) : 0) + "px");
});
panel.addEventListener("click", u => { if (u.target === panel) zavri(); });  // ťuknutie vedľa panela
for (const druh of ["pointerdown", "keydown", "input"]) panel.addEventListener(druh, odpocet);

export function pripojPanely(koren) {
  koren.append(panel, otazka, hlaska);
  let popis = dom.popis;
  pocuvaj(() => {
    // Zmenili sa práva alebo zariadenia: otvorený panel sa postaví znova.
    if (otvoreny?.[0] === "merace" && !dom.ide) { zavri(); return; }
    if (dom.popis !== popis) { popis = dom.popis; if (otvoreny) { const o = otvoreny; try { otvor(...o); } catch { zavri(); } } return; }
    obnovVsetko();
  });
}
export {cislo, pocet};
