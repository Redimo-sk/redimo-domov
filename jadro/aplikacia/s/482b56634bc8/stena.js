// Tablet na stene: čas, počasie, jedna veta o dome, vlákno dňa, izby a šesť dlaždíc, cez ktoré sa ovláda celý byt.
import {h, ikona, vymenIkonu, text, znak, skry, zoznam, stupne, teplota as teplotaIzby, pocet, hodiny, denSlovom, datum, hodina, mena, merane, velke} from "./zaklad.js";
import {asistentka, dom, stav, prvok, teraz} from "./spojenie.js";
import {vlakno} from "./vlakno.js";
import {otvor, smieKurit} from "./panely.js";
import {mriezka} from "./kamery.js";
import {daSaOdomknut, jeTablet, odomknute, zamkni} from "./tablet.js";

const kratke = nazov => nazov.split(" a ")[0];
// Stenu vidí každý, kto prejde okolo. Udalosti z vlastného kalendára preto ukazuje len telefón.
export const plan = () => (dom.stena.plan || []).filter(u => !u.osobne || document.documentElement.dataset.forma !== "stena");

export function dlazdice() {
  const svetla = () => Object.keys(dom.popis.prvky).filter(id => prvok(id).druh === "svetlo" && stav(id).zapnuty).length;
  const sprava = !jeTablet() || dom.popis.stranky.length > 0;  // na spoločnom tablete až po PIN človeka, ktorý na ňu má právo
  const vecer = () => { const n = hodina(teraz()); return n >= 20 || n < 4; }, rano = () => { const n = hodina(teraz()); return n >= 4 && n < 9; };
  return [
    {co: "svetla", nazov: "Svetlá", obrazok: "ziarovka", je: () => Object.values(dom.popis.prvky).some(p => p.druh === "svetlo"),
      stav: () => { const n = svetla(); return [n ? (n > 1 && n < 5 ? "svietia " : "svieti ") + n : "nič nesvieti", n ? "svetlo" : ""]; }},
    {co: "teplo", nazov: "Teplo", obrazok: "teplota", je: () => Object.values(dom.popis.prvky).some(p => p.druh === "kurenie"),
      stav: () => { const k = dom.stena.kurenie?.stav; return "kurenie" in dom.stena ? [k ? {"kúri": "kúrime", "nekúri": "nekúrime"}[k] || k : smieKurit() ? "bez údajov" : "teploty", k === "kúri" ? "teplo" : k === "porucha" ? "zle" : ""] : ["", ""]; }},
    {co: "hudba", nazov: "Hudba", obrazok: "hudba", je: () => !!dom.popis.hudba,
      stav: () => { const s = dom.stena.hudba; return [s?.zapnuty ? s.text.replace(/^Hrá: /, "").split(" · ")[0] : "ticho", s?.zapnuty ? "hra" : ""]; }},
    {co: "televizor", nazov: "Televízor", obrazok: "televizor", je: () => !!dom.popis.televizor,
      stav: () => { const s = stav("televizor"); return [s.zapnuty ? "zapnutý" : "vypnutý", s.zapnuty ? "hra" : ""]; }},
    {co: "rutiny", nazov: "Rutiny", obrazok: "rutiny", je: () => dom.popis.akcie.length > 0,
      stav: () => { const id = vecer() ? "dobru_noc" : rano() ? "odchod" : "film"; return [prvok(id)?.nazov || "scény a režimy", ""]; }},
    {co: "kamery", nazov: "Kamery", obrazok: "kamera", je: () => dom.popis.kamery && dom.popis.domacnost.hlavna && document.documentElement.dataset.forma === "telefon", stav: () => ["pozrieť", ""]},
    {co: "domacnost", nazov: sprava ? "Dom" : "Tablet", obrazok: sprava ? "domov" : "nastavenia", je: () => sprava || !!globalThis.Obal, stav: () => [sprava ? "celá správa" : "nastavenie", ""]},
  ].filter(d => d.je());
}

export function udalosti() {
  const {slnko, budik} = dom.stena, von = plan().filter(u => !u.cely).map(u => ({kedy: u.od, nazov: u.nazov, druh: "udalost", poradie: 0}));
  if (budik?.kedy) von.push({kedy: budik.kedy, nazov: "budík", druh: "budik", poradie: 0});
  if (slnko?.vychod) von.push({kedy: slnko.vychod, nazov: "východ slnka", druh: "slnko", poradie: 1});
  if (slnko?.zapad) von.push({kedy: slnko.zapad, nazov: "západ slnka", druh: "slnko", poradie: 1});
  return von.sort((a, b) => a.kedy < b.kedy ? -1 : 1);
}

// Jedna veta o dome: poplach, potom to, čo chce pozornosť, inak pokoj.
export const inaDomacnost = () => dom.popis?.domacnost?.hlavna === false;
export const kVete = () => otvor(inaDomacnost() ? "domacnost" : "pozor");
export function veta() {
  const {pozor = [], dom_ide, pripaja} = dom.stena;
  if (!dom.ide) return {uroven: "pozor", text: "Dom teraz neodpovedá, skúšame sa spojiť.", viac: ""};
  // O inej než hlavnej domácnosti dom nevie, či je v nej všetko v poriadku, preto to ani nepovie.
  if (inaDomacnost()) return {uroven: "ok", text: "Z tejto domácnosti tu máme zatiaľ len kamery.", viac: ""};
  const vypadok = pozor.find(u => u.id === "dom");
  if (dom_ide === false && !pozor[0]?.kriticke) return {uroven: "pozor", text: vypadok?.text || "Dom teraz neposiela údaje.", viac: ""};
  if (pripaja && !pozor.length) return {uroven: "pozor", text: "Dom sa po reštarte pripája k zariadeniam.", viac: ""};
  if (!pozor.length) return {uroven: "ok", text: "Doma je všetko v poriadku.", viac: ""};
  // Známe veci, ktoré počkajú, sa nehlásia ako novina, ale ani nezamlčia: ostáva po nich počet.
  const [prve] = pozor.filter(u => !u.pocka);
  if (!prve) return {uroven: "ok", text: "Doma je pokoj.", viac: pocet(pozor.length, "vec", "veci", "vecí") + " na neskôr"};
  return {uroven: prve.kriticke ? "poplach" : "pozor", text: prve.kratko || prve.text, viac: pozor.length > 1 ? "a ďalšie " + (pozor.length - 1) : ""};
}

export const sviatok = () => plan().filter(u => u.cely && datum(u.od) <= datum(teraz()) && datum(new Date(+new Date(u.do) - 1000)) >= datum(teraz())).map(u => u.nazov).slice(0, 2);
export const maMeniny = () => dom.stena.meniny ? (dom.stena.meniny.includes(" a ") ? "meniny majú " : "meniny má ") + dom.stena.meniny : "";

// Budík, alarm a otvorené dvere: značky pod ľuďmi, vždy na tom istom mieste a celým slovom, aby aj z diaľky povedali, čoho sa týkajú.
export function znacky() {
  const {budik, alarm, otvorene = []} = dom.stena, von = [];
  if (dom.popis.rozhovor && document.documentElement.dataset.forma === "stena") von.push({ikona: "kardea", co: "kardea", druh: "kardea", text: asistentka(), popis: "Napísať správu"});
  const kto = odomknute();
  if (kto) von.push({ikona: "zamok", co: "zamkni", druh: "kardea", text: kto.meno, odpocet: true, popis: "Zamknúť. Teraz odomkol: " + kto.meno});
  else if (daSaOdomknut()) von.push({ikona: "zamok", co: "pin", text: "Odomknúť", popis: "Odomknúť viac PIN-om"});
  if (budik) von.push({ikona: "budik", co: dom.popis.budik ? "budik" : "den", text: budik.kedy ? "Budík " + (datum(budik.kedy) === datum(teraz()) ? "" : "zajtra ") + hodiny(budik.kedy) : "Budík vypnutý", popis: budik.veta});
  if (alarm) von.push({ikona: "stit", co: "otvorene", druh: alarm === "poplach" ? "zle" : null, text: {zapnuty: "Alarm zapnutý", vypnuty: "Alarm vypnutý", poplach: "Alarm hlási poplach"}[alarm]});
  if (dom.ide && !dom.popis.spolocny?.tablet && ["vlastnik", "dospely"].includes(dom.popis.relacia.uloha))
    von.push({ikona: "kvapka", co: "merace", text: "Merače", popis: "Merače a odpočty"});
  const kupit = dom.stena.nakup?.length;
  if (dom.stena.nakup) von.push({ikona: "kosik", co: "nakup", text: kupit ? "Nákup " + kupit : "Nákup", popis: kupit ? "Nákupný zoznam, položiek " + kupit : "Nákupný zoznam je prázdny"});
  const n = otvorene.length;
  if (n) {
    const okna = otvorene.filter(o => o.druh === "okno").length;
    const [malo, vela] = !okna ? ["otvorené dvere", "otvorených dverí"] : okna === n ? ["otvorené okná", "otvorených okien"] : ["otvorené dvere a okná", "otvorených dverí a okien"];
    von.push({ikona: "dvere", co: "otvorene", druh: "pozor", text: n === 1 ? "Otvorené " + otvorene[0].nazov.toLowerCase() : n + " " + (n < 5 ? malo : vela), popis: "Otvorené: " + mena(otvorene.map(o => o.nazov))});
  }
  return von;
}
export const znacka = z => h("button.znacka", {type: "button", "aria-label": z.popis, data: {druh: z.druh, co: z.co}, onclick: () => z.co === "zamkni" ? zamkni() : otvor(z.co)}, ikona(z.ikona), z.text, z.odpocet && h("b"));

export function stena() {
  const hod = h("span"), min = h("span"), cas = h("time.s-cas", {}, hod, h("i", {}, ":"), min), den = h("p.s-den"), sviatky = h("p.s-sviatok");
  const pocIkona = ikona("oblak", "s-poc-ikona"), teplota = h("strong"), pocText = h("span"), zajtraIkona = ikona("oblak"), zajtra = h("span"), zajtraRiadok = h("p.s-zajtra", {}, zajtraIkona, zajtra);
  const osoby = h("span.osoby"), doma = h("p.s-doma", {}, ikona("domov"), osoby), bodka = h("span.v-bodka", {"aria-hidden": "true"}), vetaText = h("span.v-text"), dalsie = h("span.v-dalsie");
  const riadokVety = h("button.s-veta", {type: "button", onclick: kVete}, bodka, vetaText, dalsie);
  const nit = vlakno(() => otvor("den")), izby = h("nav.s-izby", {"aria-label": "Miestnosti"}), dok = h("nav.s-dok", {"aria-label": "Ovládanie domu"});
  const pata = h("p.s-pata", {role: "status"}), riadokZnaciek = h("div.s-znacky"), kamery = mriezka();
  const el = h("main.stena", {}, h("header.s-hore", {}, h("div.s-lavo", {}, cas, den, sviatky),
    h("section.s-pocasie", {"aria-label": "Počasie"}, h("p.s-teraz", {}, pocIkona, teplota), h("p.s-poc-text", {}, pocText), zajtraRiadok, h("div.s-stav", {}, riadokZnaciek, doma))),
    riadokVety, kamery.el, nit.el, izby, dok, pata);
  let popis = null, obnovIzby = [], obnovDok = [], naplnenie = "";

  // Všetko sa musí zmestiť bez posúvania, aj s dlhou vetou alebo s viac miestnosťami. Keď treba, zmenší sa celá obrazovka naraz.
  function zmesti(podpis) {
    if (podpis === naplnenie || !el.clientHeight) return;
    naplnenie = podpis;
    const styl = document.documentElement.style;
    styl.setProperty("--mierka", 1);
    // Značky sú vedľa dátumu, smú zabrať len to, čo po ňom ostane. Keď je ich viac, zalomia sa.
    const rozsah = document.createRange();
    rozsah.selectNodeContents(den);
    el.style.setProperty("--datum", (rozsah.getBoundingClientRect().width / parseFloat(getComputedStyle(document.documentElement).fontSize)).toFixed(2) + "rem");
    for (let i = 0, m = 1; i < 4 && el.scrollHeight > el.clientHeight + 1; i++) styl.setProperty("--mierka", m = Math.max(.6, m * el.clientHeight / el.scrollHeight * .99));
  }

  function postav() {
    popis = dom.popis;
    znak(izby, "data-vela", popis.izby.length > 9 ? "" : null);
    // Iná domácnosť nemá deň ani miestnosti, na ich mieste sú jej kamery.
    skry(kamery.el, !inaDomacnost() || !popis.kamery);
    skry(nit.el, inaDomacnost());
    skry(izby, !popis.izby.length);
    obnovIzby = popis.izby.map(i => {
      const t = h("strong"), svieti = h("span.i-svieti", {"aria-hidden": "true"}), nazov = h("span.i-nazov", {}, kratke(i.nazov));
      const tl = h("button.izba", {type: "button", "aria-label": i.nazov, onclick: () => otvor("izba", i.id)}, nazov, t, svieti);
      izby.append(tl);
      return () => {
        const s = dom.stavy[i.id] || {};
        text(t, teplotaIzby(s));
        znak(t, "data-stare", s.kedy ? "" : null);
        text(svieti, s.svieti || "");
        znak(tl, "data-svieti", s.svieti ? "" : null);
        tl.setAttribute("aria-label", i.nazov + ", " + [teplotaIzby(s), merane(s.kedy, teraz())].filter(Boolean).join(", ") + (s.svieti ? ", svieti " + pocet(s.svieti, "svetlo", "svetlá", "svetiel") : ""));
      };
    });
    obnovDok = dlazdice().map(d => {
      const napis = h("span.k-stav"), tl = h("button.dlazdica-doku", {type: "button", onclick: () => otvor(d.co)}, ikona(d.obrazok), h("span.k-text", {}, h("span.k-nazov", {}, d.nazov), napis));
      dok.append(tl);
      return () => { const [t, druh] = d.stav(); text(napis, t); znak(tl, "data-druh", druh || null); };
    });
  }

  function obnov() {
    if (!dom.popis) return;
    if (popis !== dom.popis) { izby.replaceChildren(); dok.replaceChildren(); postav(); }
    const ted = teraz(), [a, b] = hodiny(ted).split(":"), {pocasie, doma: ludia = []} = dom.stena;
    text(hod, a); text(min, b);
    cas.setAttribute("datetime", ted.toISOString().slice(0, 16));
    text(den, denSlovom(ted));
    const popisDna = [...sviatok(), maMeniny()].filter(Boolean).join(", ");
    text(sviatky, velke(popisDna));
    skry(pocIkona, !pocasie?.ikona);
    if (pocasie?.ikona) vymenIkonu(pocIkona, pocasie.ikona);
    text(teplota, pocasie ? stupne(pocasie.teplota) : "");
    text(pocText, velke([pocasie?.text, pocasie?.pocitova != null && Math.abs(pocasie.pocitova - pocasie.teplota) >= 1 ? "pocitovo " + stupne(pocasie.pocitova, 0) : ""].filter(Boolean).join(", ")));
    const z = pocasie?.zajtra;
    skry(zajtraRiadok, !z);
    if (z) { vymenIkonu(zajtraIkona, z.ikona); text(zajtra, "Zajtra " + stupne(z.min, 0) + " až " + stupne(z.max, 0) + (z.text ? ", " + z.text : "")); }
    skry(doma, !ludia.length);
    zoznam(osoby, ludia, o => h("span.osoba", {data: {doma: o.doma === null ? "?" : o.doma ? "1" : "0"}}, h("i", {"aria-hidden": "true"}), o.meno, h("span.vidno-citacke", {}, o.doma === null ? " nevieme" : o.doma ? " je doma" : " je preč")));
    zoznam(riadokZnaciek, znacky(), znacka);
    const v = veta();
    znak(riadokVety, "data-uroven", v.uroven);
    znak(riadokVety, "data-dlha", v.text.length > 46 ? (v.text.length > 78 ? "2" : "1") : null);
    text(vetaText, v.text);
    text(dalsie, v.viac);
    skry(dalsie, !v.viac);
    if (kamery.el.hasAttribute("hidden")) nit.obnov(+ted, udalosti()); else kamery.obnov();
    obnovIzby.forEach(f => f());
    obnovDok.forEach(f => f());
    zmesti(JSON.stringify([v.text, v.viac, den.textContent, sviatky.textContent, znacky().map(z => z.text), ludia.length, popis.izby.length, innerWidth, innerHeight]));
    text(pata, dom.ide ? "" : dom.cas ? "Posledné údaje sú z " + hodiny(new Date(dom.cas)) + "." : "");
    skry(pata, dom.ide || !dom.cas);
  }
  // Rozmery platia až s načítaným písmom, dovtedy sa meralo náhradné.
  document.fonts?.ready.then(() => { naplnenie = ""; obnov(); });
  return {el, obnov};
}
export {mena};
