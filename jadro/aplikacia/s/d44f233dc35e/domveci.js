// Zariadenia inej než hlavnej domácnosti: zoznam po miestach na úvodnej obrazovke a panel jedného z nich. Čo sa smie nastaviť, rozhoduje server.
import {h, ikona, text, znak, aria, skry, velke, zoznam} from "./zaklad.js";
import {dom, oznam, vybav} from "./spojenie.js";
import {OBSAH, otvor, povedz} from "./panely.js";
import {BEZ_STAVU, nastavenia} from "./dalsiemoznosti.js";

const OBNOV_MS = 60000, PO_CHYBE_MS = 15000;
const LIMIT_MS = 25000;  // zmenu cez výrobcu dom potvrdí až po chvíli
const NEUPLNE = "Zoznam zariadení neprišiel celý. O chvíľu ho načítame znova.";
const riadkyZname = new Map();  // id → posledný známy riadok, aby mal panel názov hneď
let znameZ;  // domácnosť, z ktorej sú
function zname() {  // po prepnutí domácnosti sa na zariadenia predošlej zabudne, nech sa pýta ktokoľvek prvý
  const teraz = dom.popis?.domacnost.id;
  if (teraz !== znameZ) { znameZ = teraz; riadkyZname.clear(); }
  return riadkyZname;
}
const pole = (x, dobry = Boolean) => Array.isArray(x) ? x.filter(dobry) : [];  // neúplná odpoveď servera nesmie zhodiť obrazovku
let zmien = 0;  // po každej zmene sa zoznam číta znova

const veta = v => velke(v.dostupne === false ? v.kedy : [v.stav, v.kedy].filter(Boolean).join(" · "));

async function nastav(id, entita, hodnota, povedat) {
  if (!dom.popis?.zariadenia || !dom.popis.nastavenie_zariadeni) return {ok: false};
  const o = await vybav("/zariadenia", {id, skupina: "ine", akcia: "nastav", entita, hodnota}, LIMIT_MS);
  if (!o.ok) povedz(o.sprava || "Nepodarilo sa. Skúste to, prosím, znova.", true);
  else if (povedat) povedz(o.sprava);
  zmien++;
  oznam();
  return o;
}

/* Jeden riadok: ťuknutie otvorí panel, vypínač sa prepne rovno tu. Nový stav sa ukáže, až keď ho dom potvrdí. */
function riadok(v) {
  let teraz = v, caka = false;
  const stav = h("span.d-stav"), el = h("div.vec", {}, h("button.vc-otvor", {type: "button", onclick: () => otvor("vec", v.id)}, ikona(v.ikona || "zariadenie"), h("span.d-text", {}, h("span.d-nazov", {}, v.nazov), stav)));
  const sp = dom.popis.nastavenie_zariadeni && v.prepni && h("button.spinac", {type: "button", role: "switch", "aria-label": v.nazov, onclick: async () => {
    if (caka || !dom.ide) return;
    const zapnute = !teraz.zapnute;  // kým dom potvrdzuje, mohol sa zoznam načítať už s novým stavom
    caka = true;
    ukaz();
    const o = await nastav(v.id, v.prepni, zapnute ? "on" : "off");
    caka = false;
    ukaz(o.ok ? {...teraz, zapnute} : teraz);
  }}, h("i"));
  if (sp) el.append(sp);
  function ukaz(nove = teraz) {
    teraz = nove;
    text(stav, veta(teraz));
    znak(el, "data-mlci", teraz.dostupne === false ? "" : null);
    znak(el, "data-caka", caka ? "" : null);
    if (sp) { aria(sp, "checked", teraz.zapnute); znak(sp, "aria-disabled", caka || !dom.ide); }
  }
  ukaz();
  return {el, ukaz};
}

// Obraz kamier je na obrazovke hneď vedľa, tu ostáva ich stav a nastavenie. Ostatné zariadenia idú preto prvé.
function skupiny(prislo) {
  const miesta = pole(prislo).map(m => ({nazov: m.nazov || "Miesto nepoznáme", veci: pole(m.veci, v => v?.id)}));
  const kamery = miesta.flatMap(m => m.veci.filter(v => v.druh === "kamera")), ine = miesta.map(m => ({...m, veci: m.veci.filter(v => v.druh !== "kamera")})).filter(m => m.veci.length);
  if (ine.length === 1 && ine[0].nazov === dom.popis.domacnost.nazov) ine[0].nazov = "Zariadenia";  // meno domácnosti je hore v hlavičke
  return kamery.length ? [...ine, {nazov: "Stav a nastavenie kamier", veci: kamery}] : ine;
}

const cely = miesta => Array.isArray(miesta) && miesta.every(m => Array.isArray(m?.veci) && m.veci.every(v => v?.id));

/* {el, obnov}. `obnov` volá, kto má zoznam na obrazovke. Server sa pýta najviac raz za minútu a po každej zmene. */
export function zoznamVeci() {
  const sprava = h("p.poznamka", {role: "status"}), miesta = h("div.vc-miesta"), el = h("div.vc-cela", {}, sprava, miesta);
  let domacnost, podpis = "", riadky = new Map(), mam = -1, dalsi = 0, ide = false;
  const povedzTu = t => { text(sprava, t); skry(sprava, !t); };

  function ukaz(zoznamMiest) {
    const novy = JSON.stringify(zoznamMiest.map(m => [m.nazov, m.veci.map(v => [v.id, v.nazov, v.ikona, v.prepni])]));
    if (novy !== podpis) {
      podpis = novy;
      riadky = new Map();
      miesta.replaceChildren(...zoznamMiest.map(m => h("section.vc-miesto", {}, h("h2", {}, m.nazov), h("div.vc-veci", {}, m.veci.map(v => { const r = riadok(v); riadky.set(v.id, r); return r.el; })))));
    }
    for (const m of zoznamMiest) for (const v of m.veci) { zname().set(v.id, v); riadky.get(v.id).ukaz(v); }
  }
  async function obnov() {
    if (!dom.popis?.zariadenia) return;
    if (domacnost !== dom.popis.domacnost.id) {  // zariadenia predošlej domácnosti tu nesmú ostať ani na chvíľu
      domacnost = dom.popis.domacnost.id;
      mam = -1;
      ukaz([]);
      povedzTu("Načítavam zariadenia…");
    }
    riadky.forEach(r => r.ukaz());
    if (ide || !dom.ide || document.hidden || mam === zmien && Date.now() < dalsi) return;
    ide = true;
    const moja = domacnost, pred = zmien, o = await vybav("/app/zariadenia", null, LIMIT_MS);
    ide = false;
    if (moja !== dom.popis?.domacnost.id) return obnov();
    mam = pred;
    const uplny = o.ok && cely(o.miesta);
    dalsi = Date.now() + (uplny ? OBNOV_MS : PO_CHYBE_MS);
    if (o.ok && Array.isArray(o.miesta)) ukaz(skupiny(o.miesta));  // bez zoznamu ostane posledný známy, ako pri výpadku
    povedzTu(o.sprava || (!o.ok ? "" : !uplny ? NEUPLNE : riadky.size ? "" : "V tejto domácnosti zatiaľ nie sú zariadenia."));
    if (mam !== zmien) obnov();  // medzitým sa niečo zmenilo
  }
  return {el, obnov};
}

OBSAH.vec = id => {
  const v = zname().get(id) || {}, stav = h("p.p-veta", {}, v.id ? veta(v) : ""), vety = h("div.vc-vety"), udaje = h("dl.vc-udaje"), cast = h("section.skupina", {hidden: true}, h("div.sk-hlava", {}, h("h3", {}, "Údaje")), udaje);
  const n = nastavenia(async () => {
    const o = await vybav("/app/zariadenia?id=" + encodeURIComponent(id), null, LIMIT_MS);
    if (o.ok) {
      Object.assign(o, {vety: pole(o.vety), udaje: pole(o.udaje, Array.isArray), moznosti: pole(dom.popis?.nastavenie_zariadeni && o.moznosti, n => Array.isArray(n?.volby))});
      text(stav, veta(o));
      zoznam(vety, o.vety, t => h("p.poznamka", {}, t));
      zoznam(udaje, o.udaje, ([meno, hodnota]) => h("div", {}, h("dt", {}, meno), h("dd", {}, hodnota)));
      skry(cast, !o.udaje.length);
      skry(vety, !o.vety.length);
      skry(n.el, !o.moznosti.length);
    }
    return o;
  }, (moznost, hodnota) => nastav(id, moznost.id, hodnota, BEZ_STAVU.includes(moznost.typ)));
  return {nadpis: v.nazov || "Zariadenie", obrazok: v.ikona || "zariadenie", deti: [stav, n.el, vety, cast], potom: n.obnov};
};
