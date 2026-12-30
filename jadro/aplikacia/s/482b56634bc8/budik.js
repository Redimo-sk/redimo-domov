// Budík: kto kedy vstáva. Zmena sa uloží hneď a platí to, čo potvrdí dom. Mení ho správca, ostatní ho vidia.
import {h, ikona, text, aria, skry} from "./zaklad.js";
import {dom, vybav} from "./spojenie.js";
import {OBSAH, povedz, sleduj, stranka} from "./panely.js";

const ODKLAD = 1200;  // čas sa zadáva po častiach, uloží sa až po dopísaní

OBSAH.budik = () => {
  const veta = h("p.p-veta", {role: "status"}, "Zisťujem budík…"), zoznam = h("div.b-riadky"), poznamka = h("p.poznamka"), zmena = h("p.poznamka", {hidden: true});
  const uroven = h("output"), menej = krok("tichsie", "minus", "Tichší začiatok zvonenia"), viac = krok("hlasnejsie", "plus", "Hlasnejší začiatok zvonenia");
  const hlasitost = h("div.b-riadok", {hidden: true}, h("span.d-nazov", {}, "Začiatok zvonenia"), h("div.b-sila", {}, menej, uroven, viac));
  const riadky = new Map();
  let teraz = null, rad = Promise.resolve();

  function krok(akcia, obrazok, popis) { return h("button.krok", {type: "button", "aria-label": popis, onclick: () => posli({akcia})}, ikona(obrazok)); }
  // Zmeny idú po jednej, každá s verziou, ktorú vrátila predošlá. Keď budík medzitým zmenil niekto iný, dom ju odmietne a ukáže, čo platí.
  function posli(polia) {
    rad = rad.then(async () => {
      const o = await vybav("/app/budik", {verzia: teraz.verzia, budik_stav: teraz.budik_stav, ...polia}, 25000);
      if (o.riadky) ukaz(o);
      if (o.sprava) povedz(o.sprava, !o.ok);
      setTimeout(nacitaj, 1500);  // dom niektoré zmeny potvrdí až po chvíli
    });
  }
  function nacitaj() {
    rad = rad.then(async () => {
      const o = veta.isConnected || !teraz ? await vybav("/app/budik") : {};
      if (o.riadky) ukaz(o); else if (!teraz) text(veta, o.sprava || "Budík sa teraz nedá načítať.");
    });
  }
  function novy(r) {
    const nazov = h("span.d-nazov"), cas = h("input.b-cas", {type: "time", required: true}), pevny = h("span.b-cas");
    const spinac = h("button.spinac", {type: "button", role: "switch", onclick: () => posli({akcia: r.id + (moj.r.zapnuty ? "_vypni" : "_zapni")})}, h("i"));
    const slovom = h("span.d-stav"), moj = {r, casovac: 0};
    cas.addEventListener("change", () => {
      clearTimeout(moj.casovac);
      moj.casovac = setTimeout(() => { moj.casovac = 0; if (cas.validity.valid && cas.value !== moj.r.cas) posli({akcia: "ulozit", [moj.r.pole]: cas.value}); }, ODKLAD);
    });
    moj.obnov = x => {
      moj.r = x;
      text(nazov, x.nazov);
      cas.setAttribute("aria-label", x.nazov + " – čas");
      spinac.setAttribute("aria-label", x.nazov + " – budík");
      if (!moj.casovac && cas.value !== (x.cas || "")) cas.value = x.cas || "";
      text(pevny, x.cas || "–");
      skry(cas, !x.mozno); skry(pevny, x.mozno);
      aria(spinac, "checked", x.zapnuty);
      skry(spinac, !teraz.smie); skry(slovom, teraz.smie);
      text(slovom, x.zapnuty == null ? "nedostupný" : x.zapnuty ? "zapnutý" : "vypnutý");
    };
    moj.el = h("div.b-riadok", {}, nazov, cas, pevny, spinac, slovom);
    riadky.set(r.id, moj);
    return moj;
  }
  function ukaz(o) {
    teraz = o;
    text(veta, o.veta.replace(/\.?$/, "."));
    for (const [id, stary] of [...riadky]) if (!o.riadky.some(r => r.id === id)) { clearTimeout(stary.casovac); stary.el.remove(); riadky.delete(id); }  // budík medzitým niekto zmazal
    o.riadky.forEach((r, i) => {
      const moj = riadky.get(r.id) || novy(r);
      if (zoznam.children[i] !== moj.el) zoznam.insertBefore(moj.el, zoznam.children[i] || null);  // presúva sa len to, čo nie je na mieste, aby písanie času neprišlo o kurzor
      moj.obnov(r);
    });
    skry(hlasitost, !o.hlasitost);
    text(uroven, o.hlasitost?.teraz);
    skry(menej, !o.smie); skry(viac, !o.smie);
    menej.disabled = !o.hlasitost?.tichsie;
    viac.disabled = !o.hlasitost?.hlasnejsie;
    text(poznamka, o.poznamka);
    skry(poznamka, !o.poznamka);
    text(zmena, o.zmena);
    skry(zmena, !o.zmena);
  }
  // Prvé načítanie a potom vždy, keď budík zmení niekto iný alebo dom.
  let znama = null;
  sleduj(veta, () => { const nova = JSON.stringify(dom.stena.budik || null); if (nova !== znama) { znama = nova; nacitaj(); } });
  return {nadpis: "Budík", obrazok: "budik", deti: [veta, zoznam, hlasitost, poznamka, zmena, stranka("/rutiny") && h("div.rad", {}, h("a.tl", {href: "/rutiny"}, ikona("rutiny"), "Celé ráno"))]};
};
