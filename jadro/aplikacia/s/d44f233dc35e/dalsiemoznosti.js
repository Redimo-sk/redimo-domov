// Ďalšie možnosti zariadenia: jeden ovládací prvok pre každý typ, ktorý pošle server. Čo sa nastaviť nesmie, server vôbec neponúkne.
import {h, text, znak, aria, skry, cislo} from "./zaklad.js";
import {dom, prvok, vybav} from "./spojenie.js";
import {dalsie, jazdec, sleduj, spinac, spytajSa, tlacidlo, volba, vykonaj} from "./panely.js";

const TLACIDIEL = 6;  // viac volieb je prehľadnejších v rozbaľovacom zozname
const ZNOVU_MS = 3000;  // pomalšie zariadenie zmenu potvrdí až po chvíli
export const BEZ_STAVU = ["tlacidlo", "tlacidla", "cislo", "text"];  // na týchto nevidno, že sa zmena podarila, preto sa to povie
const miest = krok => (String(krok).split(".")[1] || "").length;

/* Prvok pre jedno nastavenie: {el, ukaz(hodnota, čaká sa na dom)}. `zmen(hodnota)` skončí, až keď je známe, čo naozaj platí. */
const TVAR = {
  prepinac(n, zmen) {
    let zapnuty = false, caka = false;  // kým dom nepotvrdil, ťuknutie povel zopakuje
    const s = spinac({nazov: n.nazov}, () => zmen(zapnuty !== caka ? "off" : "on"));
    return {el: s.el, ukaz: (x, dlho = false) => s.ukaz({zapnuty: zapnuty = x === "on", caka: caka = dlho, dlho})};
  },
  tlacidlo: (n, zmen) => ({el: tlacidlo(n.nazov, () => zmen("stlac")), ukaz() {}}),
  tlacidla: (n, zmen) => ({nadpis: true, el: h("div.volby", {role: "group", "aria-label": n.nazov}, n.volby.map(([k, t]) => tlacidlo(t, () => zmen(k), {trieda: ".male"}))), ukaz() {}}),
  vyber(n, zmen) {
    let teraz = "";
    if (n.volby.length <= TLACIDIEL) {
      const el = volba(n.nazov, n.volby.map(([id, nazov]) => ({id, nazov})), () => teraz, zmen);
      return {nadpis: true, el, ukaz: x => { teraz = x; el.oznac(); }};
    }
    const el = h("select", {class: "n-pole", "aria-label": n.nazov, onchange: () => zmen(el.value)}, h("option", {value: "", disabled: true, hidden: true}, "Vyberte"), n.volby.map(([k, t]) => h("option", {value: k}, t)));
    return {nadpis: true, el, ukaz: x => { el.value = n.volby.some(([k]) => k === x) ? x : ""; }};
  },
  posuvnik(n, zmen) {
    const j = jazdec({nazov: n.nazov, min: n.min, max: n.max, krok: n.krok, slovom: x => [cislo(x, miest(n.krok)), n.jednotka].filter(Boolean).join(" ")}, zmen);
    return {nadpis: true, el: j.el, ukaz: x => j.ukaz(+x)};
  },
  cislo: (n, zmen) => pole(n, zmen, {type: "number", inputmode: "decimal", min: n.min, max: n.max, step: n.krok, required: true}),
  text: (n, zmen) => pole(n, zmen, {type: "text", minlength: n.min, maxlength: n.max, required: n.min > 0, autocomplete: "off"}),
};
function pole(n, zmen, vlastnosti) {
  let pise = false;  // rozpísané sa neprepíše, keď sa medzitým zmení iné nastavenie
  const vstup = h("input.n-pole", {...vlastnosti, "aria-label": n.nazov, oninput: () => { pise = true; }});
  const el = h("form.n-pridat", {onsubmit: u => { u.preventDefault(); pise = false; zmen(vstup.value); }}, vstup, h("button.tl", {"aria-label": "Nastaviť – " + n.nazov}, "Nastaviť"));
  return {nadpis: true, el, ukaz: x => { if (!pise && vstup.value !== x) vstup.value = x; }};
}

/* Nastavenia jedného zariadenia: {el, ukaz, obnov}. `nacitaj()` vráti odpoveď servera s poľom moznosti,
   `posli(moznost, hodnota, odoslane)` pošle zmenu a povie, keď sa nepodarila.
   Keď zmena odišla a čaká sa už len na zariadenie, zavolá `odoslane`. */
export function nastavenia(nacitaj, posli, prazdne = "") {
  const sprava = h("p.poznamka", {role: "status"}, "Načítavam…"), zoznam = h("fieldset.mo-zoznam"), el = h("div.moznosti", {}, sprava, zoznam);
  let platne = null, podpis = "", prvky = [], rad = Promise.resolve(), caka = 0;

  function ukaz(moznosti) {
    platne = moznosti;
    const nove = moznosti.filter(n => TVAR[n.typ]), novy = JSON.stringify(nove.map(({hodnota, ...n}) => n));  // typ, ktorý aplikácia ešte nepozná, preskočí
    if (novy !== podpis) {
      podpis = novy;
      prvky = nove.map(n => TVAR[n.typ](n, x => zmen(n, String(x))));
      zoznam.replaceChildren(...prvky.map(({el, nadpis}, i) => h("div.moznost", {}, nadpis && h("span.d-nazov", {"aria-hidden": "true"}, nove[i].nazov + (nove[i].typ === "cislo" && nove[i].jednotka ? " (" + nove[i].jednotka + ")" : "")),
        el, nove[i].pomoc && h("p.d-popis", {}, nove[i].pomoc))));
    }
    prvky.forEach((p, i) => p.ukaz(nove[i].hodnota));
    skry(zoznam, !nove.length);
    povedzTu(nove.length ? "" : prazdne);
  }
  function povedzTu(veta) { text(sprava, veta); skry(sprava, !veta); }
  async function obnov() {
    const o = await nacitaj();
    if (o.ok) return ukaz(o.moznosti || []);
    if (platne) ukaz(platne);  // čo človek práve zvolil a nevieme, či to platí, sa za platné nevydáva
    povedzTu(o.sprava || "Možnosti sa teraz nedajú načítať.");
  }
  // Zmeny idú po jednej. Po poslednej sa prečíta, čo dom naozaj potvrdil.
  async function zmen(n, hodnota) {
    if (n.potvrd && !(n.typ === "prepinac" && hodnota === "off") && !await spytajSa(n.potvrd)) return ukaz(platne);  // vypnúť sa dá hneď
    caka++;
    znak(zoznam, "data-caka", "");
    let vysledok;
    const odoslane = dalej => () => {  // na pomalé zariadenie ďalšie zmeny nečakajú
      const i = platne.filter(x => TVAR[x.typ]).findIndex(x => x.id === n.id);
      if (prvky[i]) prvky[i].ukaz(hodnota, true);
      znak(zoznam, "data-caka", "dlho");
      dalej();
    };
    const moje = rad = rad.then(() => new Promise(dalej => { vysledok = posli(n, hodnota, odoslane(dalej)); vysledok.then(dalej, dalej); }));
    await moje;
    const o = await vysledok;
    if (--caka) return;
    await obnov();
    znak(zoznam, "data-caka", null);
    if (!o.ok) setTimeout(() => { if (el.isConnected && !caka) obnov(); }, ZNOVU_MS);
  }
  return {el: sleduj(el, () => { zoznam.disabled = !dom.ide; }), ukaz, obnov};
}

// Pri prvku miestnosti sa možnosti načítajú, až keď ich človek otvorí, a pri každom otvorení čerstvé.
dalsie.moznosti = id => {
  const n = nastavenia(() => vybav("/app/moznosti?prvok=" + encodeURIComponent(id)), (moznost, hodnota, odoslane) =>
    vykonaj(id, "nastav", hodnota, {entita: moznost.id, odoslane, oznam: BEZ_STAVU.includes(moznost.typ)}),
  "Toto zariadenie teraz ďalšie možnosti neponúka.");
  const tl = h("button.farba", {type: "button", "aria-expanded": "false", "aria-label": "Ďalšie možnosti – " + prvok(id).nazov, onclick: () => {
    const otvorit = tl.getAttribute("aria-expanded") !== "true";
    aria(tl, "expanded", otvorit);
    skry(n.el, !otvorit);
    if (otvorit) n.obnov();
  }}, "Ďalšie možnosti");
  skry(n.el, true);
  return [tl, n.el];
};
