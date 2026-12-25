// Telefón: tá istá domácnosť na výšku. Hore jedna veta a deň, pod ňou ovládanie palcom, nižšie miestnosti.
import {h, ikona, vymenIkonu, text, znak, aria, skry, zoznam, stupne, teplota as teplotaIzby, pocet, hodiny, datum, denSlovom, merane, velke} from "./zaklad.js";
import {dom, stav, prvok, teraz} from "./spojenie.js";
import {otvor, vykonaj} from "./panely.js";
import {mriezka} from "./kamery.js";
import {dlazdice, veta, udalosti, sviatok, maMeniny, znacky, znacka, kVete} from "./stena.js";

export function telefon() {
  const nazov = h("h1"), prepni = h("button.m-prepni", {type: "button", hidden: true, "aria-label": "Prepnúť domácnosť", onclick: () => otvor("domacnosti")}, ikona("dolu")), kamery = mriezka(), nadpisIzieb = h("h2.m-nadpis"), den = h("p.m-den"), pocIkona = ikona("oblak"), teplota = h("strong"), pocText = h("span");
  const bodka = h("span.v-bodka", {"aria-hidden": "true"}), vetaText = h("span.v-text"), dalsie = h("span.v-dalsie");
  const riadokVety = h("button.s-veta", {type: "button", onclick: kVete}, bodka, vetaText, dalsie);
  const osoby = h("span.osoby"), doma = h("p.s-doma", {}, ikona("domov"), osoby), plan = h("ul.plan"), planTl = h("button.m-plan", {type: "button", onclick: () => otvor("den"), "aria-label": "Plán dneška a zajtrajška"}, plan);
  const dok = h("nav.m-dok", {"aria-label": "Ovládanie domu"}), izby = h("nav.m-izby", {"aria-label": "Miestnosti"}), pata = h("p.s-pata", {role: "status"}), riadokZnaciek = h("div.s-znacky");
  const kardea = h("button.m-kardea", {type: "button", onclick: () => otvor("kardea")}, ikona("kardea"), "Napíšte Kardei");
  const el = h("main.telefon", {}, h("header.m-hlava", {}, h("div", {}, h("div.m-nazov", {}, nazov, prepni), den), h("p.m-pocasie", {}, pocIkona, teplota, pocText)),
    pata, riadokVety, planTl, dok, nadpisIzieb, izby, kamery.el, h("div.s-stav", {}, doma, riadokZnaciek), kardea);
  let popis = null, obnovIzby = [], obnovDok = [];

  function postav() {
    popis = dom.popis;
    text(nazov, popis.domacnost.nazov || "Redimo Domov");
    skry(kardea, !popis.rozhovor);
    znak(el, "data-kardea", popis.rozhovor ? "" : null);
    // Iná domácnosť nemá miestnosti ani ovládanie, má svoje kamery. V hlavnej sú kamery v paneli.
    skry(prepni, popis.domacnosti.length < 2);
    text(nadpisIzieb, popis.izby.length ? "Miestnosti" : "Kamery");
    skry(nadpisIzieb, !popis.izby.length && !popis.kamery);
    skry(kamery.el, popis.izby.length || !popis.kamery);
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
        const s = stav(hlavne);
        if (s.dostupny && dom.ide) vykonaj(hlavne, s.zapnuty ? "vypni" : "zapni", null, {ocakavam: {zapnuty: !s.zapnuty}});
      }}, ikona("ziarovka"));
      if (sp) riadok.append(sp);
      izby.append(riadok);
      return () => {
        const s = dom.stavy[i.id] || {};
        text(t, teplotaIzby(s));
        znak(t, "data-stare", s.kedy ? "" : null);
        text(stavIzby, (s.svieti ? (s.svieti > 1 && s.svieti < 5 ? "svietia " : "svieti ") + pocet(s.svieti, "svetlo", "svetlá", "svetiel") : "nič nesvieti") + (s.kedy ? ", teplota " + merane(s.kedy, teraz()).replace("merané", "meraná") : ""));
        znak(riadok, "data-svieti", s.svieti ? "" : null);
        if (sp) { aria(sp, "checked", stav(hlavne).zapnuty); znak(sp, "aria-disabled", !stav(hlavne).dostupny || !dom.ide); }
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
    skry(planTl, !blizke.length);
    skry(doma, !ludia.length);
    zoznam(osoby, ludia, o => h("span.osoba", {data: {doma: o.doma === null ? "?" : o.doma ? "1" : "0"}}, h("i", {"aria-hidden": "true"}), o.meno, h("span.vidno-citacke", {}, o.doma === null ? " nevieme" : o.doma ? " je doma" : " je preč")));
    zoznam(riadokZnaciek, znacky(), znacka);
    if (!kamery.el.hasAttribute("hidden")) kamery.obnov();
    obnovIzby.forEach(f => f());
    obnovDok.forEach(f => f());
    text(pata, dom.ide ? "" : dom.cas ? "Bez spojenia. Posledné údaje sú z " + hodiny(new Date(dom.cas)) + "." : "Bez spojenia.");
    skry(pata, dom.ide);
  }
  return {el, obnov};
}
