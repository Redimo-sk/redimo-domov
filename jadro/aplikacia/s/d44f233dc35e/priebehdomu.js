import {asistentka} from "./spojenie.js";
// Priebeh celého domu: čo Asistentka kde počula, čo povedala a čo urobila. Najnovšie je dole a dopĺňa sa samo.
// Rovnaký je v aplikácii aj na stránke Asistentka na portáli. Ako sa údaje čítajú a čo sa posúva, dostane od nich.
import {h, text, skry, pocet, hodiny} from "./zaklad.js";

const OBNOV_MS = 4000, PO_CHYBE_MS = 15000, SVOJE_MS = 180000;
const NEPOZERA = () => document.hidden;
const PRAZDNY = {dnes: "Dnes zatiaľ nie sú záznamy.", inak: "V tento deň nie sú záznamy.", izba: "V tejto izbe v ten deň nič nebolo."};

// Odpoveď je obyčajný text. Značky zvýraznenia, ktoré v nej niekedy ostanú, by na obrazovke prekážali.
export const cisty = t => t.replace(/\*\*|__/g, "").replace(/^[ \t]*[*-][ \t]+/gm, "• ").trim();
const citacke = t => h("span.vidno-citacke", {}, t);
const kde = z => [z.miesto, z.zariadenie, z.kto].filter(Boolean).join(" · ");
const cas = z => h("time", {datetime: new Date(z.kedy).toISOString()}, hodiny(new Date(z.kedy)));

/* Jeden záznam. Prepis je presne taký, aký Asistentka dostala, aj keď sa pomýlila. */
function zaznam(z) {
  const casti = [h("p.pd-kedy", {}, cas(z), " ", h("span", {}, [z.nazov, kde(z)].filter(Boolean).join(" · ")))];
  if (z.pocula) casti.push(h("p.pd-pocula", {}, citacke("Počula: "), z.pocula));
  if (z.povedala) casti.push(h("div.pd-povedala", {}, h("p", {}, citacke("Povedala: "), cisty(z.povedala)), z.odkial && h("p.pd-odkial", {}, z.odkial)));
  if (z.caka) casti.push(h("p.pd-poznamka", {}, asistentka() + " premýšľa…"));
  if (z.urobila?.length) casti.push(h("ul.pd-urobila", {"aria-label": "Čo urobila"}, z.urobila.map(x => h("li", {}, x))));
  if (z.poznamka) casti.push(h("p.pd-poznamka", {}, z.poznamka));
  return h("li", {data: {druh: z.druh}}, casti);
}

/* Reč, ktorá nebola pre ňu, by rozhovory zaplavila. Susedné vety sú preto v jednom riadku, ktorý sa dá otvoriť. */
function nevsimla(skupina, otvorena, prepni) {
  const prva = skupina[0], posledna = skupina[skupina.length - 1], od = hodiny(new Date(prva.kedy)), po = hodiny(new Date(posledna.kedy));
  const miesta = [...new Set(skupina.map(z => z.miesto || z.zariadenie).filter(Boolean))].join(", ");
  const el = h("details", {}, h("summary", {}, (od === po ? od : od + " – " + po) + " · " + pocet(skupina.length, "veta, ktorá nebola", "vety, ktoré neboli", "viet, ktoré neboli") + " pre ňu" + (miesta ? " · " + miesta : "")),
    h("ul", {}, skupina.map(z => h("li", {}, cas(z), " ", z.pocula, z.poznamka && h("small", {}, " " + z.poznamka)))));
  el.open = otvorena;
  el.addEventListener("toggle", () => prepni(el.open));
  return h("li", {data: {druh: "nevsimla"}}, el);
}

/* {el, spusti, zastav, pridaj}. `citaj({den, izba, podpis})` vráti odpoveď servera, `jeDole` či človek číta najnovšie, `naKoniec` ho tam posunie. */
export function priebehDomu({citaj, jeDole, naKoniec}) {
  const den = h("select", {class: "pd-volba", "aria-label": "Deň"}), izba = h("select", {class: "pd-volba", "aria-label": "Izba"});
  const sprava = h("p.pd-sprava", {role: "status"}, "Načítavam…"), zoznam = h("ol.pd-zoznam");
  const dennik = h("div", {role: "log", "aria-live": "off", "aria-label": "Priebeh celého domu"}, zoznam);  // čítačka hlási až to, čo pribudne
  const nove = h("button.pd-nove", {type: "button", hidden: true, onclick: () => { skry(nove, true); naKoniec(); }}, "Nové záznamy");
  const el = h("section.pd", {}, h("div.pd-filter", {}, den, izba), sprava, dennik, nove);
  const hotove = new Map(), otvorene = new Set();  // kľúč riadku → {podpis, prvok}; otvorené riadky viet, ktoré neboli pre ňu
  let svoje = [], zaznamy = [], podpis = "", casovac = 0, ide = false, bezi = false, prve = true, posun = 0;  // o koľko sa hodiny domu líšia od hodín tohto zariadenia

  function volby(pole, moznosti) {
    const novy = JSON.stringify(moznosti), zvolena = pole.value, prva = pole.selectedIndex <= 0;  // kto pozerá dnešok, po polnoci pokračuje novým dňom
    if (pole.podpis === novy) return;
    pole.podpis = novy;
    pole.replaceChildren(...moznosti.map(([hodnota, nazov]) => h("option", {value: hodnota}, nazov)));
    if (!prva && moznosti.some(([hodnota]) => hodnota === zvolena)) pole.value = zvolena;
  }

  function nakresli() {
    const vsetky = [...zaznamy, ...svoje].sort((a, b) => a.kedy - b.kedy), riadky = [];
    for (const z of vsetky) {
      const posledny = riadky[riadky.length - 1];
      if (z.druh !== "nevsimla") riadky.push({kluc: z.id, z});
      else if (posledny?.skupina) posledny.skupina.push(z);
      else riadky.push({kluc: "n" + z.id, skupina: [z]});
    }
    const zname = new Set(riadky.map(r => r.kluc)), bol = jeDole();
    for (const k of [...hotove.keys()]) if (!zname.has(k)) { hotove.get(k).prvok.remove(); hotove.delete(k); }
    let pred = null, pribudlo = false;
    for (const r of riadky) {
      const p = JSON.stringify(r.z || r.skupina);
      let stary = hotove.get(r.kluc);
      if (stary?.podpis !== p) {
        const prvok = r.z ? zaznam(r.z) : nevsimla(r.skupina, otvorene.has(r.kluc), ano => { if (ano) otvorene.add(r.kluc); else otvorene.delete(r.kluc); });
        if (stary) stary.prvok.replaceWith(prvok); else pribudlo = true;
        hotove.set(r.kluc, stary = {podpis: p, prvok});
      }
      const miesto = pred ? pred.nextSibling : zoznam.firstChild;
      if (miesto !== stary.prvok) zoznam.insertBefore(stary.prvok, miesto);
      pred = stary.prvok;
    }
    if (prve || bol) naKoniec();
    else if (pribudlo) skry(nove, false);
    if (prve) setTimeout(() => dennik.setAttribute("aria-live", "polite"), 1000);
    prve = false;
  }

  async function obnov() {
    clearTimeout(casovac);
    if (!bezi || !el.isConnected) return zastav();  // zavretý panel sa už nepýta
    let dalsi = OBNOV_MS;
    if (!NEPOZERA() && !ide) {
      ide = true;
      const dotaz = {den: den.value, izba: izba.value, podpis}, o = await citaj(dotaz);
      ide = false;
      if (!bezi) return;
      if (den.value !== dotaz.den || izba.value !== dotaz.izba) return obnov();  // medzitým si človek vybral iné
      if (!o.ok) { text(sprava, o.sprava || "Záznamy sa teraz nedajú načítať."); skry(sprava, false); dalsi = PO_CHYBE_MS; }
      else {
        posun = o.cas - Date.now();
        if (!o.rovnake) {
          podpis = o.podpis;
          zaznamy = o.zaznamy;
          volby(den, o.dni);
          volby(izba, [["", "Celý dom"], ...o.izby]);
        }
        // Čo človek práve napísal, je tu hneď. Keď ten istý rozhovor príde z domu, ostane len ten.
        const pred = svoje.length;
        svoje = svoje.filter(s => Date.now() - s.pridane < SVOJE_MS && !zaznamy.some(z => s.zaznam != null && z.id === s.zaznam));
        if (!o.rovnake || svoje.length !== pred) nakresli();
        const nic = !zaznamy.length && !svoje.length;
        text(sprava, nic ? izba.value ? PRAZDNY.izba : den.selectedIndex > 0 ? PRAZDNY.inak : PRAZDNY.dnes : [o.skratene && "Zobrazené sú najnovšie záznamy tohto dňa.", o.bez_oznamov && "Oznamy domu sa teraz nedajú načítať, chýbajú tu."].filter(Boolean).join(" "));
        skry(sprava, !sprava.textContent);
      }
    }
    if (bezi) casovac = setTimeout(obnov, dalsi);
  }
  const ine = () => { podpis = ""; prve = true; svoje = []; dennik.setAttribute("aria-live", "off"); obnov(); };
  den.addEventListener("change", ine);
  izba.addEventListener("change", ine);
  const hned = () => { if (!NEPOZERA() && !ide) obnov(); };
  function zastav() { bezi = false; clearTimeout(casovac); document.removeEventListener("visibilitychange", hned); }

  return {
    el, zastav,
    spusti() { if (bezi) return; bezi = true; document.addEventListener("visibilitychange", hned); obnov(); },
    /* Rozhovor, ktorý človek práve napísal. Vráti funkciu, ktorou sa doplní odpoveď. */
    pridaj(otazka, zariadenie, kto) {
      if (izba.value || den.selectedIndex > 0) { izba.value = ""; den.selectedIndex = 0; ine(); }  // napísané patrí k dnešku a k celému domu
      const z = {id: "s" + Date.now(), kedy: Date.now() + posun, pridane: Date.now(), druh: "text", nazov: "Písomne", zariadenie, kto, pocula: otazka, caka: true};
      svoje.push(z);
      nakresli();
      naKoniec();
      return (povedala, zaznam) => { svoje = povedala === null ? svoje.filter(s => s.id !== z.id) : svoje.map(s => s.id === z.id ? {...s, povedala, zaznam, caka: false, pridane: Date.now()} : s); nakresli(); };
    },
  };
}
