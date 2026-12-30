// Vlákno dňa: zväzok svetelných vlákien od rána po zajtrajšok. Guľôčka je teraz, svetelné body sú udalosti.
import {h, svg, hodiny, datum, denTyzdna} from "./zaklad.js";

const PRED = 2, PO = 25, HOD = 3600e3;  // koľko hodín je vidno za nami a pred nami
const V = 100, STRED = 50;  // výška kresby, na šírku sa roztiahne
const VLAKNA = [[-6, 46, .42, .4], [-3, 30, .66, 1.5], [-1, 17, .5, 2.8], [.5, 8, .74, 3.5], [2, 24, .58, 4.4], [5, 52, .36, 5.3], [-2, 38, .52, 2.2], [3, 34, .8, .9]];
const polnocPo = teraz => { let t = teraz; const den = datum(teraz); while (datum(t) === den) t += 60000 * (datum(t + HOD) === den ? 60 : 1); return Math.floor(t / 60000) * 60000; };
const podiel = ms => (ms / HOD + PRED) / (PRED + PO);
const TERAZ = podiel(0);

// Vlákna sa v guľôčke stretnú a za ňou sa zas rozvinú, tak ako v znaku Redimo.
function vyska([posun, a, f, faza], x) {
  const d = Math.abs(x - TERAZ), roztvor = Math.min(1, d * 2.4 + d * d * 5);
  return STRED + roztvor * (posun * 2 + a * Math.sin(faza + x * 9.5 * f)) * (1 - .25 * x);
}
const hlavne = x => vyska(VLAKNA[3], x);

function ciara(v, od, po) {
  const body = [];
  for (let i = 0, n = Math.max(2, Math.round((po - od) * 90)); i <= n; i++) {
    const x = od + (po - od) * i / n;
    body.push((x * 1000).toFixed(1) + " " + vyska(v, x).toFixed(2));
  }
  return "M" + body.join("L");
}

export function vlakno(otvor) {
  const prechod = (id, ...zastavky) => svg("linearGradient", {id, gradientUnits: "userSpaceOnUse", x1: 0, x2: 1000, y1: 0, y2: 0},
    ...zastavky.map(([o, farba, sila]) => svg("stop", {offset: o, "stop-color": farba, "stop-opacity": sila})));
  const kresba = svg("svg", {class: "vl-kresba", viewBox: `0 0 1000 ${V}`, preserveAspectRatio: "none", "aria-hidden": "true"},
    svg("defs", {}, prechod("vl-pred", [0, "#0d6ba0", 0], [TERAZ, "#6dd0ee", .75]),
      prechod("vl-po", [TERAZ, "#d8f6ff", 1], [.2, "#12b0c4", .95], [.62, "#0d6ba0", .8], [1, "#0d6ba0", .1])));
  VLAKNA.forEach((v, i) => {
    kresba.append(...[svg("path", {d: ciara(v, 0, TERAZ), stroke: "url(#vl-pred)", class: "vl-nit"}),
      i === 3 && svg("path", {d: ciara(v, TERAZ, 1), stroke: "url(#vl-po)", class: "vl-nit vl-ziara"}),
      svg("path", {d: ciara(v, TERAZ, 1), stroke: "url(#vl-po)", class: "vl-nit" + (i === 3 ? " vl-hlavna" : "")})].filter(Boolean));
  });
  const gulka = h("span.vl-teraz", {"aria-hidden": "true"}), body = h("ol.vl-body", {"aria-label": "Čo nás čaká"});
  const el = h("button.vlakno", {type: "button", onclick: otvor, "aria-label": "Plán dneška a zajtrajška"}, kresba, gulka, body);
  gulka.style.left = TERAZ * 100 + "%";
  let podpis = "";

  function obnov(teraz, udalosti) {
    const sirka = el.clientWidth, minuta = Math.floor(teraz / 60000);
    const nove = JSON.stringify([minuta, sirka, udalosti]);
    if (nove === podpis || !sirka) return;
    podpis = nove;
    const dnes = datum(teraz), okraj = parseFloat(getComputedStyle(el).getPropertyValue("--okraj")) * parseFloat(getComputedStyle(document.documentElement).fontSize) || 0;
    body.replaceChildren();
    const polnoc = polnocPo(teraz);
    udalosti = [...udalosti, {kedy: polnoc, nazov: denTyzdna(new Date(polnoc + HOD * 12)), druh: "polnoc", poradie: 2}];
    // Najprv udalosti ľudí, potom slnko: keď je tesno, prednosť na popis má to, čo si niekto naplánoval.
    const vidno = udalosti.map(u => ({...u, x: podiel(new Date(u.kedy) - teraz)})).filter(u => u.x > .005 && u.x < .985);
    const obsadene = [];
    for (const u of [...vidno].sort((a, b) => a.poradie - b.poradie || a.x - b.x)) {
      const bod = h("li.vl-bod", {data: {druh: u.druh}}, h("span.vl-znacka"), h("span.vl-popis", {},
        u.druh === "polnoc" ? null : [h("span.vidno-citacke", {}, datum(new Date(u.kedy)) === dnes ? "" : "zajtra "), h("strong", {}, hodiny(new Date(u.kedy))), " "], u.nazov));
      bod.style.left = u.x * 100 + "%";
      bod.style.top = hlavne(u.x) / V * 100 + "%";
      body.append(bod);
      const popis = bod.lastElementChild, w = popis.offsetWidth, x = u.x * sirka;
      const od = u.druh === "polnoc" ? x - w / 2 : Math.min(Math.max(x - 14, okraj), sirka - okraj - w), volne = strana => !obsadene.some(o => o.strana === strana && od < o.po + 22 && od + w > o.od - 22);
      const strana = u.druh !== "polnoc" && volne("hore") ? "hore" : volne("dolu") ? "dolu" : null;
      if (!strana) { popis.classList.add("vidno-citacke"); continue; }
      obsadene.push({strana, od, po: od + w});
      bod.dataset.strana = strana;
      popis.style.left = od - x + "px";
    }
    body.append(...[...body.children].sort((a, b) => parseFloat(a.style.left) - parseFloat(b.style.left)));
  }
  addEventListener("resize", () => { podpis = ""; });
  return {el, obnov};
}
