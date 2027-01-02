// Telefón: tá istá domácnosť na výšku. Hore jedna veta a deň, pod ňou ovládanie palcom, nižšie miestnosti.
import {h, ikona, vymenIkonu, text, znak, aria, skry, zoznam, stupne, teplota as teplotaIzby, pocet, hodiny, datum, denSlovom, merane, velke} from "./zaklad.js";
import {asistentka, dom, stav, prvok, prepnut, teraz} from "./spojenie.js";
import {otvor, vykonaj, znakCakania} from "./panely.js";
import {mriezka} from "./kamery.js";
import {mapaDomu} from "./mapa.js";
import {ponuka as ponukaPozadia} from "./behnapozadi.js";
import {zoznamVeci} from "./domveci.js";
import {zariadenie} from "./panely.js";
import {dlazdice, veta, udalosti, sviatok, maMeniny, znacky, znacka, kVete, inaDomacnost} from "./stena.js";

function ponukaOdtlacku() {
  const spravy = zariadenie.ponuka();
  return {el: spravy?.el || h("div", {hidden: true}), obnov: () => spravy?.obnov(true)};
}

export function telefon() {
  try { sessionStorage.setItem("app-okno", "1"); sessionStorage.removeItem("app-stoji"); } catch { /* stránky portálu budú vyzerať ako v prehliadači */ }
  const nazov = h("h1"), prepni = h("button.m-prepni", {type: "button", hidden: true, "aria-label": "Prepnúť domácnosť", onclick: () => otvor("domacnosti")}, ikona("dolu")), kamery = mriezka(), veci = zoznamVeci(), nadpisIzieb = h("h2.m-nadpis", {}, "Miestnosti"), nadpisKamier = h("h2.m-nadpis", {}, "Kamery"), den = h("p.m-den"), pocIkona = ikona("oblak"), teplota = h("strong"), pocText = h("span");
  const bodka = h("span.v-bodka", {"aria-hidden": "true"}), vetaText = h("span.v-text"), dalsie = h("span.v-dalsie");
  const riadokVety = h("button.s-veta", {type: "button", onclick: kVete}, bodka, vetaText, dalsie);
  const osoby = h("span.osoby"), doma = h("p.s-doma", {}, ikona("domov"), osoby), plan = h("ul.plan"), planTl = h("button.m-plan", {type: "button", onclick: () => otvor("den"), "aria-label": "Plán dneška a zajtrajška"}, plan);
  const dok = h("nav.m-dok", {"aria-label": "Ovládanie domu"}), izby = h("nav.m-izby", {"aria-label": "Miestnosti"}), pata = h("p.s-pata", {role: "status"}), riadokZnaciek = h("div.s-znacky");
  const rozhovor = h("button.m-rozhovor", {type: "button", onclick: () => otvor("rozhovor")}, ikona("rozhovor"), "Napíšte správu");
  const bezPlanu = h("button.tl", {type: "button", hidden: true, onclick: () => otvor("kdesme")}, ikona("poloha"), "Kde sme");
  const mapa = mapaDomu(), odtlacok = ponukaOdtlacku(), beh = ponukaPozadia(),
    lista = h("nav.m-lista", {"aria-label": "Hlavná navigácia"});
  const el = h("main.telefon", {}, h("header.m-hlava", {}, h("div", {}, h("div.m-nazov", {}, nazov, prepni), den), h("p.m-pocasie", {}, pocIkona, teplota, pocText)),
    pata, odtlacok.el, beh.el, riadokVety, planTl, dok, bezPlanu, mapa.el, nadpisIzieb, izby, nadpisKamier, kamery.el, veci.el, h("div.s-stav", {}, doma, riadokZnaciek), rozhovor, lista);
  let popis = null, obnovIzby = [], obnovDok = [];

  function postav() {
    popis = dom.popis;
    text(nazov, popis.domacnost.nazov || "Redimo Domov");
    // Spodná lišta je stále na očiach a tá istá ako na stránkach portálu. Domov je táto obrazovka a Asistentka sa otvorí rovno tu.
    const polozky = popis.lista || [];
    // Asistentka je v spodnej lište, druhé tlačidlo by bolo navyše. Ostáva len na serveri, ktorý lištu neposiela.
    const pisat = popis.rozhovor && !polozky.some(p => p.cesta === "/chat");
    rozhovor.replaceChildren(ikona("rozhovor"), asistentka());
    skry(rozhovor, !pisat);
    skry(bezPlanu, !mapa.smie());
    znak(el, "data-rozhovor", pisat ? "" : null);
    lista.replaceChildren(...polozky.map(p => h("a", {href: p.cesta === "/" ? "/app/" : p.cesta, "aria-current": p.cesta === "/" ? "page" : null, onclick: u => {
      if (p.cesta === "/") { u.preventDefault(); scrollTo(0, 0); }
      else if (p.cesta === "/chat" && popis.rozhovor) { u.preventDefault(); otvor("rozhovor"); }
    }}, ikona(p.ikona), p.nazov)));
    skry(lista, !polozky.length);
    znak(document.documentElement, "data-lista", polozky.length ? "" : null);
    // Hlavná domácnosť má kamery v paneli, iná rovno pod svojimi miestnosťami. Člen má zoznam aj pod miestnosťami.
    skry(prepni, popis.domacnosti.length < 2);
    for (const el of [nadpisIzieb, izby]) skry(el, !popis.izby.length);
    for (const el of [nadpisKamier, kamery.el]) skry(el, !inaDomacnost() || !popis.kamery);
    skry(veci.el, !popis.zariadenia);
    obnovDok = dlazdice().map(d => {
      const napis = h("span.k-stav"), tl = h("button.dlazdica-doku", {type: "button", onclick: () => otvor(d.co)}, ikona(d.obrazok), h("span.k-text", {}, h("span.k-nazov", {}, d.nazov), napis));
      dok.append(tl);
      return () => { const [t, druh] = d.stav(); text(napis, t); znak(tl, "data-druh", druh || null); };
    });
    obnovIzby = popis.izby.map(i => {
      const t = h("strong"), stavIzby = h("span.d-stav"), svetla = i.prvky.filter(id => prvok(id).druh === "svetlo" && prvok(id).smie);
      const hlavne = svetla[0];
      const riadok = h("div.m-izba", {}, h("button.m-otvor", {type: "button", onclick: () => otvor("izba", i.id)}, ikona(i.ikona || "domov"), h("span.d-text", {}, h("span.d-nazov", {}, i.nazov), stavIzby), t));
      // Izba s jedným svetlom ho má rovno v riadku, pri viacerých sa vyberá v izbe.
      const sp = svetla.length === 1 && h("button.m-svetlo", {type: "button", role: "switch", "aria-label": prvok(hlavne).nazov + " – " + i.nazov, onclick: () => {
        const s = stav(hlavne), zapnuty = prepnut(s);
        if (s.dostupny && dom.ide) vykonaj(hlavne, zapnuty ? "zapni" : "vypni", null, {ocakavam: {zapnuty}});
      }}, ikona("ziarovka"));
      if (sp) riadok.append(sp);
      izby.append(riadok);
      return () => {
        const s = dom.stavy[i.id] || {};
        text(t, teplotaIzby(s));
        znak(t, "data-stare", s.kedy ? "" : null);
        text(stavIzby, (s.svieti ? (s.svieti > 1 && s.svieti < 5 ? "svietia " : "svieti ") + pocet(s.svieti, "svetlo", "svetlá", "svetiel") : i.prvky.some(id => prvok(id).druh === "svetlo") ? "nič nesvieti" : pocet(i.prvky.length, "zariadenie", "zariadenia", "zariadení")) + (s.kedy ? ", teplota " + merane(s.kedy, teraz()).replace("merané", "meraná") : ""));
        znak(riadok, "data-svieti", s.svieti ? "" : null);
        if (sp) {
          aria(sp, "checked", stav(hlavne).zapnuty);
          znakCakania(sp, stav(hlavne));
          znak(sp, "aria-disabled", !stav(hlavne).dostupny || !dom.ide);
        }
      };
    });
  }

  function obnov() {
    if (!dom.popis) return;
    if (popis !== dom.popis) { izby.replaceChildren(); dok.replaceChildren(); postav(); }
    const ted = teraz(), {pocasie, doma: ludia = []} = dom.stena;
    text(den, [denSlovom(ted), ...sviatok(), maMeniny()].filter(Boolean).join(", "));
    skry(pocIkona, !pocasie?.ikona);
    if (pocasie?.ikona) vymenIkonu(pocIkona, pocasie.ikona);
    text(teplota, pocasie ? stupne(pocasie.teplota) : "");
    text(pocText, velke(pocasie?.text || ""));
    const v = veta();
    znak(riadokVety, "data-uroven", v.uroven);
    text(vetaText, v.text);
    text(dalsie, v.viac);
    skry(dalsie, !v.viac);
    const dnes = datum(ted), vsetky = udalosti().filter(u => new Date(u.kedy) > ted), ludske = vsetky.filter(u => u.druh !== "slnko"), blizke = (ludske.length ? ludske : vsetky).slice(0, 3);
    zoznam(plan, blizke.map(u => [datum(u.kedy) === dnes ? hodiny(u.kedy) : "zajtra " + hodiny(u.kedy), velke(u.nazov)]), ([kedy, co]) => h("li", {}, h("strong", {}, kedy), h("span", {}, co)));
    const ponuka = dom.popis.relacia.dennik || typeof dom.popis.relacia.kalendar === "boolean";
    if (!blizke.length && ponuka) plan.replaceChildren(h("li", {}, "Kalendár a prehľady"));
    skry(planTl, !blizke.length && !ponuka);
    skry(doma, !ludia.length);
    zoznam(osoby, ludia, o => h("span.osoba", {data: {doma: o.doma === null ? "?" : o.doma ? "1" : "0"}}, h("i", {"aria-hidden": "true"}), o.meno, h("span.vidno-citacke", {}, o.doma === null ? " nevieme" : o.doma ? " je doma" : " je preč")));
    zoznam(riadokZnaciek, znacky(), znacka);
    for (const cast of [kamery, veci]) if (!cast.el.hasAttribute("hidden")) cast.obnov();
    mapa.obnov();
    odtlacok.obnov();
    beh.obnov();
    obnovIzby.forEach(f => f());
    obnovDok.forEach(f => f());
    text(pata, dom.ide ? "" : dom.cas ? "Bez spojenia. Posledné údaje sú z " + hodiny(new Date(dom.cas)) + "." : "Bez spojenia.");
    skry(pata, dom.ide);
  }
  return {el, obnov, koniec: mapa.koniec};
}
