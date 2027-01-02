// Tablet na stene: čas, počasie, jedna veta o dome, vlákno dňa, izby a dlaždice na ovládanie domácnosti.
import {h, svg, ikona, vymenIkonu, text, znak, skry, zoznam, stupne, teplota as teplotaIzby, pocet, hodiny, denSlovom, datum, hodina, mena, merane, velke} from "./zaklad.js";
import {asistentka, dom, tablet, stav, prvok, teraz} from "./spojenie.js";
import {vlakno} from "./vlakno.js";
import {mapaDomu} from "./mapa.js";
import {otvor, maHodiny, smieKurit, izbaNaStene} from "./panely.js";
import {mriezka} from "./kamery.js";
import {zoznamVeci} from "./domveci.js";
import {daSaOdomknut, jeTablet, odomknute, sledujBateriu, zamkni} from "./tablet.js";

const kratke = nazov => nazov.split(" a ")[0];
// Stenu vidí každý, kto prejde okolo. Udalosti z vlastného kalendára preto ukazuje len telefón.
export const plan = () => (dom.stena.plan || []).filter(u => !u.osobne || document.documentElement.dataset.forma !== "stena");

export function dlazdice() {
  const svetla = () => Object.keys(dom.popis.prvky).filter(id => prvok(id).druh === "svetlo" && stav(id).zapnuty).length;
  const sprava = !jeTablet() || dom.popis.stranky.length > 0;  // na spoločnom tablete až po PIN človeka, ktorý na ňu má právo
  return [
    {co: "svetla", nazov: "Svetlá", obrazok: "ziarovka", je: () => Object.values(dom.popis.prvky).some(p => p.druh === "svetlo"),
      stav: () => { const n = svetla(); return [n ? (n > 1 && n < 5 ? "svietia " : "svieti ") + n : "nič nesvieti", n ? "svetlo" : ""]; }},
    {co: "teplo", nazov: "Teplo", obrazok: "teplota", je: () => Object.values(dom.popis.prvky).some(p => p.druh === "kurenie"),
      stav: () => { const k = dom.stena.kurenie?.stav; return "kurenie" in dom.stena ? [k ? {"kúri": "kúrime", "nekúri": "nekúrime"}[k] || k : smieKurit() ? "bez údajov" : "teploty", k === "kúri" ? "teplo" : k === "porucha" ? "zle" : ""] : ["", ""]; }},
    {co: "hudba", nazov: "Hudba", obrazok: "hudba", je: () => !!dom.popis.hudba,
      stav: () => { const s = dom.stena.hudba; return [s?.zapnuty ? s.text.replace(/^Hrá: /, "").split(" · ")[0] : "ticho", s?.zapnuty ? "hra" : ""]; }},
    {co: "televizor", nazov: "Televízor", obrazok: "televizor", je: () => !!dom.popis.televizor,
      stav: () => { const s = stav("televizor"); return [s.zapnuty ? "zapnutý" : "vypnutý", s.zapnuty ? "hra" : ""]; }},
    {co: "rutiny", nazov: "Rutiny", obrazok: "rutiny", je: () => dom.popis.akcie.length > 0 || dom.popis.rezimy.length > 0,
      stav: () => { const id = dom.popis.akcie[0]; return [prvok(id)?.nazov || "scény a režimy", ""]; }},
    {co: "kamery", nazov: "Kamery", obrazok: "kamera", je: () => dom.popis.kamery && dom.popis.domacnost.hlavna !== false && document.documentElement.dataset.forma === "telefon", stav: () => ["pozrieť", ""]},
    // Časť O Redimo Domov v nej vidí každý, aj spoločný tablet bez PIN-u. Čo sa smie meniť, stráži panel sám.
    {co: "domacnost", nazov: sprava ? "Dom" : "Tablet", obrazok: sprava ? "domov" : "nastavenia", je: () => sprava || !!dom.popis.povod?.nazov || !!(globalThis.Obal?.spravca && daSaOdomknut()), stav: () => [sprava ? "celá správa" : "nastavenie", ""]},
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
export const kVete = () => otvor(inaDomacnost() && !dom.stena.pozor?.length ? "domacnost" : "pozor");
export function veta() {
  const {pozor = [], dom_ide, pripaja} = dom.stena;
  if (!dom.ide) return {uroven: "pozor", text: "Dom teraz neodpovedá, skúšame sa spojiť.", viac: ""};
  // O inej než hlavnej domácnosti dom nevie, či je v nej všetko v poriadku, preto to ani nepovie.
  if (inaDomacnost() && !pozor.length) {
    const {izby = [], kamery, zariadenia} = dom.popis, co = [izby.length ? "miestnosti" : zariadenia && "zariadenia", kamery && "kamery"].filter(Boolean);
    return {uroven: "ok", text: !co.length ? "Z tejto domácnosti tu zatiaľ nič nemáme." : co[0] === "kamery" ? "Z tejto domácnosti tu máme zatiaľ len kamery." : velke(co.join(" a ")) + " tejto domácnosti.", viac: ""};
  }
  const vypadok = pozor.find(u => u.id === "dom");
  if (dom_ide === false && !pozor[0]?.kriticke) return {uroven: "pozor", text: vypadok?.text || "Dom teraz neposiela údaje.", viac: ""};
  if (pripaja && !pozor.length) return {uroven: "pozor", text: "Dom sa po reštarte pripája k zariadeniam.", viac: ""};
  const tichych = dom.stena.tiche?.length || 0;  // stíšené sa nehlásia, ale ani nezamlčia
  if (!pozor.length) return {uroven: "ok", text: tichych ? "Doma je pokoj." : "Doma je všetko v poriadku.", viac: tichych ? tichych + " stíšené" : ""};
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
  if (dom.popis.rozhovor && document.documentElement.dataset.forma === "stena") von.push({ikona: "rozhovor", co: "rozhovor", druh: "rozhovor", text: asistentka(), popis: "Napísať asistentke"});
  const kto = odomknute();
  if (kto) von.push({ikona: "zamok", co: "zamkni", druh: "rozhovor", text: kto.meno, odpocet: true, popis: "Zamknúť. Teraz odomkol: " + kto.meno});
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

// Pôvodný prepínač v kresbe sa stará aj o mierku, skupiny a priblíženie.
function podlazia(el, dok, rad, detail, cela, vypadok) {
  let domov, zvolene, miestnost, pozorovatel, vrat, kresba;
  function izba(id) {
    pozorovatel?.disconnect();
    miestnost = id;
    const o = izbaNaStene(id);
    znak(el, "data-izba", o ? "" : null);
    skry(dok, !!o);
    skry(detail, !o);
    if (!o) return detail.replaceChildren();
    const obsah = h("div.s-obsah", {}, o.deti);
    const listuj = smer => {
      if (innerHeight > innerWidth) obsah.scrollTop += smer * obsah.clientHeight;
      else obsah.scrollLeft += smer * (obsah.clientWidth + parseFloat(getComputedStyle(obsah).columnGap));
    };
    const krok = (smer, nazov) => h("button.tl.male", {type: "button", "aria-label": nazov, onclick: () => listuj(smer)}, smer < 0 ? "‹" : "›");
    const spat = krok(-1, "Predchádzajúca strana"), dalej = krok(1, "Ďalšia strana");
    const strany = h("div.rad", {}, spat, dalej);
    function sipky() {
      const vyska = innerHeight > innerWidth;
      skry(spat, (vyska ? obsah.scrollTop : obsah.scrollLeft) <= 1);
      skry(dalej, vyska ? obsah.scrollTop + obsah.clientHeight >= obsah.scrollHeight - 1 : obsah.scrollLeft + obsah.clientWidth >= obsah.scrollWidth - 1);
      skry(strany, spat.hidden && dalej.hidden);
    }
    detail.replaceChildren(h("div.sk-hlava", {}, h("h2", {}, o.nadpis), strany,
      h("button.zavriet", {type: "button", "aria-label": "Prehľad", onclick: () => izba(null)}, ikona("krizik"))), obsah);
    obsah.addEventListener("scroll", sipky);
    sipky();
    if (globalThis.ResizeObserver) {
      pozorovatel = new ResizeObserver(sipky);
      for (const prvok of [obsah, ...obsah.querySelectorAll(".sk-hlava, .mriezka > *, :scope > p, :scope > .rad")]) pozorovatel.observe(prvok);
    }
  }
  function priprav(plan) {
    kresba = plan;
    const volby = [...plan.querySelectorAll("[data-podlazie]")];
    domov = volby.find(b => b.dataset.podlazie === "podlazie-" + dom.popis.spolocny.podlazie) || volby[0];
    const tlacidla = volby.map(b => h("button.tl", {type: "button", "aria-label": b.getAttribute("aria-label"), onclick: () => prepni(b)},
      b === domov && ikona("domov"), b.getAttribute("aria-label")));
    function prepni(b, zavri = true) {
      zvolene = b;
      if (zavri) izba(null);
      b.click();
      tlacidla.forEach((tl, i) => znak(tl, "aria-pressed", String(volby[i] === b)));
    }
    rad.replaceChildren(...tlacidla);
    const lista = plan.querySelectorAll(".podorys-lista")[0];
    if (lista) {
      lista.prepend(rad);
      lista.append(plan.querySelector(".priblizenie"), cela);
    }
    vrat = () => prepni(domov);
    if (domov) prepni(domov, false);
  }
  const mapa = mapaDomu({priprav, izba, vypadok});
  function navrat() {
    if (kresba && kresba.dataset.vrstva !== "vsetko") kresba.querySelector('[data-nastav-vrstvu="vsetko"]')?.click();
    if (domov && (zvolene !== domov || kresba.hasAttribute("data-priblizene"))) vrat();
    else if (miestnost) izba(null);
  }
  return {mapa, izba, navrat, get miestnost() { return miestnost; }, koniec() { mapa.koniec(); izba(null); }};
}

export function stena() {
  const hod = h("span"), min = h("span"), bodky = h("i", {}, ":"), den = h("p.s-den"), sviatky = h("p.s-sviatok");
  const obycajny = h("time.s-cas"), tlacidloCasu = h("button.s-cas", {type: "button", onclick: () => otvor("hodiny")});
  let cas;
  const pocIkona = ikona("oblak", "s-poc-ikona"), teplota = h("strong"), pocText = h("p.s-poc-text"), zajtraIkona = ikona("oblak"), zajtra = h("span"), zajtraRiadok = h("p.s-zajtra", {}, zajtraIkona, zajtra);
  const osoby = h("span.osoby"), doma = h("p.s-doma"), bodka = h("span.v-bodka", {"aria-hidden": "true"}), vetaText = h("span.v-text"), dalsie = h("span.v-dalsie");
  const riadokVety = h("button.s-veta", {type: "button", onclick: kVete}, bodka, vetaText, dalsie);
  const nit = vlakno(() => otvor("den")), izby = h("nav.s-izby", {"aria-label": "Miestnosti"}), dok = h("nav.s-dok", {"aria-label": "Ovládanie domu"});
  const pata = h("p.s-pata", {role: "status"}), riadokZnaciek = h("div.s-znacky"), kamery = mriezka(), veci = zoznamVeci(), ina = h("div.s-ina", {}, kamery.el, veci.el);
  const rad = h("nav.s-podlazia", {hidden: true, "aria-label": "Podlažia"}), detail = h("section.s-detail", {hidden: true});
  let panel, verzia, chybaMapy = false, caka, zapisujem = false, znova = 0;
  const upozornenia = h("button.s-pocet", {hidden: true, type: "button", onclick: kVete});
  const volby = h("div.s-volby"), akcie = h("div.s-akcie", {}, volby);
  const udaje = h("div.s-udaje"), stavMapy = h("div.s-stav", {}, upozornenia);
  const cela = h("button.s-cela", {type: "button", onclick: () => zvacsi(!el.hasAttribute("data-cela"))});
  // Stráž posiela aj skutočný únik s ID snímača. Výpadok stráže má ID voda a počká.
  const unik = () => dom.stena.pozor?.some(u => !u.pocka && (u.id === "voda" || (u.kriticke && u.id.startsWith("voda_"))));
  const vystraha = () => dom.stena.alarm === "poplach" || dom.stena.osoba || unik() ||
    dom.stena.pozor?.some(u => !u.pocka && ["alarm", "poplach", "dym", "plyn"].includes(u.id));
  function zvacsi(ano) {
    if (ano && (vystraha() || !dom.ide)) return;
    if (panel?.miestnost) panel.izba(null);
    znak(el, "data-cela", ano ? "" : null);
    if (!ano && el.hasAttribute("data-plan")) prisposob();
    cela.replaceChildren(ano ? "Späť" : svg("svg", {class: "ik", viewBox: "0 0 24 24", "aria-hidden": "true"},
      svg("path", {d: "M9 3H3v6 M15 3h6v6 M3 15v6h6 M21 15v6h-6"})));
    znak(cela, "aria-label", ano ? "Späť" : "Celá obrazovka");
  }
  const prepnut = h("button.s-zobrazenie", {type: "button", hidden: true, onclick() {
    caka = panel ? "prehlad" : "mapa";
    znova = 0;
    prekresli();
  }});
  // Zápisy idú po jednom. Počas výpadku má posledné ťuknutie prednosť aj pred novým popisom domu.
  async function uloz() {
    if (dom.popis?.spolocny?.zobrazenie == null || dom.popis.podorys == null) { caka = null; return; }
    if (!caka || zapisujem || !dom.ide || !jeTablet() || Date.now() < znova) return;
    zapisujem = true;
    const co = caka;
    let uspesne = false;
    try { uspesne = (await tablet("/app/tablet/zobrazenie", {co})).ok; }
    catch { /* Voľba ostane na ďalší pokus. */ }
    finally { zapisujem = false; }
    if (co !== caka) return uloz();
    if (uspesne && jeTablet()) {
      dom.popis.spolocny.zobrazenie = co;
      dom.podpis = null;  // ďalší popis musí prevziať aj prípadnú zmenu správcu
      caka = null;
    } else znova = Date.now() + 15000;
  }
  function prekresli() {
    popis = null;
    naplnenie = "";
    obnov();
  }
  function vypadok(chyba) {
    if (chybaMapy === chyba) return;
    chybaMapy = chyba;
    prekresli();
  }
  const hore = h("header.s-hore"), terazVonku = h("p.s-teraz", {}, pocIkona, teplota);
  const sprava = h("span"), pruh = h("div.s-bateria", {hidden: true}, ikona("pozor"), sprava);
  const el = h("main.stena", {}, pruh, hore, riadokVety, ina, nit.el, izby, rad, cela, dok, detail, pata, prepnut);
  let slaba = false;
  const odpoj = jeTablet() ? sledujBateriu(b => {
    const p = b?.percent, platna = Number.isInteger(p) && p >= 0 && p <= 100 && typeof b.nabija === "boolean";
    if (b?.nabija) slaba = false;
    else if (platna) slaba = p < (slaba ? 23 : 20);
    skry(pruh, !platna || !slaba);
    znak(document.documentElement, "data-bateria", platna && slaba ? p < 10 ? "kriticka" : "slaba" : null);
    znak(pruh, "data-kriticka", platna && slaba && p < 10 ? "" : null);
    text(sprava, platna && slaba ? "Tablet nie je pripojený k nabíjačke, batéria " + p + " %" + (p < 10 ? ". O chvíľu sa vypne." : "") : "");
    if (el.isConnected) obnov();
  }) : null;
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

  function prisposob() {
    if (el.hasAttribute("data-cela")) return;
    // Najprv ustúpia popisy značiek, ostane ikona s počtom.
    znak(stavMapy, "data-kratko", null);
    znak(stavMapy, "data-malo", null);
    if (stavMapy.scrollWidth > stavMapy.clientWidth) {
      znak(stavMapy, "data-kratko", "");
      if (stavMapy.scrollWidth > stavMapy.clientWidth) znak(stavMapy, "data-malo", "");
    }
    if (pocText.scrollWidth > pocText.clientWidth || udaje.scrollWidth > udaje.clientWidth)
      text(den, den.textContent.replace(/^(..)[^ ]+ /, "$1 "));
    if (dom.stena.pocasie?.text && pocText.scrollWidth > pocText.clientWidth) text(pocText, velke(dom.stena.pocasie.text));
  }

  function postav() {
    const otvorena = popis?.domacnost.id === dom.popis.domacnost.id && panel?.miestnost;
    popis = dom.popis;
    const dostupna = jeTablet() && !inaDomacnost() && popis.podorys != null && popis.spolocny.podlazie != null && popis.spolocny.zobrazenie != null;
    const chceMapu = dostupna && (caka || popis.spolocny.zobrazenie) !== "prehlad";
    const nova = chceMapu && JSON.stringify([popis.domacnost.id, popis.podorys, popis.spolocny.podlazie,
      popis.relacia.prava?.includes("kamery"), popis.spolocny.ludia_skryti]);
    if (nova !== verzia) {
      zvacsi(false);
      panel?.koniec();
      panel?.mapa.el.remove();
      rad.replaceChildren();
      el.append(rad, cela);
      verzia = nova;
      chybaMapy = false;
      panel = chceMapu ? podlazia(el, dok, rad, detail, cela, vypadok) : null;
      if (panel) el.append(panel.mapa.el);
    }
    const maPlan = !!panel && !chybaMapy;
    doma.replaceChildren(ikona("domov"), osoby);
    if (maPlan) {
      udaje.replaceChildren(cas, den, terazVonku, pocText);
      akcie.append(prepnut);
      stavMapy.replaceChildren(doma, riadokZnaciek, upozornenia);
      hore.replaceChildren(udaje, akcie, stavMapy);
    } else {
      el.append(prepnut);
      hore.replaceChildren(h("div.s-lavo", {}, cas, den, sviatky),
        h("section.s-pocasie", {"aria-label": "Počasie"}, terazVonku, pocText, zajtraRiadok, h("div.s-stav", {}, riadokZnaciek, doma)));
    }
    skry(prepnut, !dostupna || chybaMapy);
    znak(el, "data-volba", dostupna && !chybaMapy ? "" : null);
    if (dostupna) prepnut.replaceChildren(...(maPlan ? ["Hodiny"] : [
      svg("svg", {class: "ik", viewBox: "0 0 24 24", "aria-hidden": "true"},
        svg("path", {d: "M2 8l10-5 10 5-10 5z M2 12l10 5 10-5 M2 16l10 5 10-5"})), "Mapa"]));
    if (otvorena) panel?.izba(popis.izby.some(i => i.id === otvorena) ? otvorena : null);
    znak(el, "data-plan", maPlan ? "" : null);
    skry(rad, !maPlan);
    skry(cela, !maPlan);
    znak(izby, "data-vela", popis.izby.length > 9 ? "" : null);
    // Iná domácnosť nemá deň ani miestnosti, na ich mieste sú jej kamery a zariadenia.
    skry(ina, !inaDomacnost());
    skry(kamery.el, !popis.kamery);
    skry(veci.el, !popis.zariadenia || popis.izby.length);
    znak(el, "data-ina", inaDomacnost() && (popis.kamery || popis.zariadenia && !popis.izby.length) ? "" : null);
    skry(nit.el, maPlan || inaDomacnost());
    skry(izby, maPlan || !popis.izby.length);
    obnovIzby = (maPlan ? [] : popis.izby).map(i => {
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
      return () => {
        const [t, druh] = d.stav();
        const kratko = {hudba: druh === "hra" ? "hrá" : t, rutiny: "scény", teplo: dom.stena.kurenie?.stav || t};
        text(napis, maPlan ? kratko[d.co] || t : t);
        znak(tl, "data-druh", druh || null);
      };
    });
  }

  function obnov() {
    if (!dom.popis) return;
    const novyCas = maHodiny() ? tlacidloCasu : obycajny;
    if (cas !== novyCas) {
      novyCas.replaceChildren(hod, bodky, min);
      cas?.replaceWith(novyCas);
      cas = novyCas;
    }
    if (popis !== dom.popis) { izby.replaceChildren(); dok.replaceChildren(); postav(); }
    uloz();
    const mapa = panel && !chybaMapy;
    const ted = teraz(), [a, b] = hodiny(ted).split(":"), {pocasie, doma: ludia = []} = dom.stena;
    text(hod, a); text(min, b);
    if (cas === tlacidloCasu) cas.setAttribute("aria-label", "Hodiny " + hodiny(ted));
    else cas.setAttribute("datetime", ted.toISOString().slice(0, 16));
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
    const odznaky = znacky();
    if (mapa && dom.stena.tiche?.length) odznaky.push({ikona: "ticho", n: dom.stena.tiche.length, co: "pozor", text: "Stíšené " + dom.stena.tiche.length});
    const unika = mapa && unik();
    const voda = mapa ? (dom.stena.pozor || []).filter(u => u.id === "voda" || u.id.startsWith("voda_")) : [];
    const nestrazi = !unika && voda.length;
    if (unika || nestrazi) odznaky.push({ikona: "kvapka", n: voda.length, co: "pozor", druh: nestrazi ? "pozor" : "zle", text: nestrazi ? "Voda sa nestráži" : "Voda"});
    if (mapa && dom.stena.osoba) odznaky.push({ikona: "dvere", co: "otvorene", druh: "zle", text: "Vchod", popis: "Človek pri dverách"});
    if (el.hasAttribute("data-cela") && (!mapa || !dom.ide || vystraha())) zvacsi(false);
    if (mapa) {
      const horePatri = z => ["rozhovor", "stit", "kosik"].includes(z.ikona);
      zoznam(volby, odznaky.filter(horePatri), znacka);
      const dolne = odznaky.filter(z => !horePatri(z));
      zoznam(riadokZnaciek, dolne.map(z => z.ikona === "dvere" && z.druh === "pozor" ? {...z, n: dom.stena.otvorene.length} : z),
        z => znacka({...z, popis: z.popis || z.text, text: [h("span.s-popis", {}, z.text), h("span.s-kolko", {}, String(z.n || 1))]}));
      const n = dom.stena.pozor?.length || 0;
      skry(upozornenia, !n);
      text(upozornenia, n ? pocet(n, "upozornenie", "upozornenia", "upozornení") : "");
      prisposob();
    } else zoznam(riadokZnaciek, odznaky, znacka);
    const v = veta();
    skry(riadokVety, mapa && dom.ide && dom.stena.dom_ide !== false && !dom.stena.pripaja && !vystraha() && v.uroven !== "poplach");
    znak(riadokVety, "data-uroven", mapa && dom.stena.alarm === "poplach" ? "poplach" : v.uroven);
    znak(riadokVety, "data-dlha", v.text.length > 46 ? (v.text.length > 78 ? "2" : "1") : null);
    const naliehave = mapa && v.uroven !== "poplach" && (dom.stena.alarm === "poplach" ? "Alarm hlási poplach." : dom.stena.osoba && "Človek pri dverách.");
    text(vetaText, naliehave || v.text);
    text(dalsie, v.viac);
    skry(dalsie, !v.viac);
    if (panel && !document.hidden && el.isConnected) panel.mapa.obnov();
    if (!mapa && !inaDomacnost()) nit.obnov(+ted, udalosti());
    else if (inaDomacnost()) for (const cast of [kamery, veci]) if (!cast.el.hasAttribute("hidden")) cast.obnov();
    obnovIzby.forEach(f => f());
    obnovDok.forEach(f => f());
    if (!mapa) zmesti(JSON.stringify([v.text, v.viac, den.textContent, sviatky.textContent, znacky().map(z => z.text), ludia.length, popis.izby.length, innerWidth, el.clientHeight]));
    text(pata, dom.ide ? "" : dom.cas ? "Posledné údaje sú z " + hodiny(new Date(dom.cas)) + "." : "");
    skry(pata, dom.ide || !dom.cas);
  }
  // Rozmery platia až s načítaným písmom, dovtedy sa meralo náhradné.
  document.fonts?.ready.then(() => { naplnenie = ""; obnov(); });
  return {el, obnov, navrat() { if (el.hasAttribute("data-cela")) zvacsi(false); panel?.navrat(); }, koniec() { odpoj?.(); znak(document.documentElement, "data-bateria", null); panel?.koniec(); }};
}
export {mena};
