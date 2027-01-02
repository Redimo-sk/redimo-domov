// Plán je kresba z údajov domácnosti. Server neposiela spustiteľný kód.
import {h, svg, ikona, skry, text, znak} from "./zaklad.js";
import {dom, stav, prvok, prepnut, vybav} from "./spojenie.js";
import {otvor, vykonaj} from "./panely.js";

function kresba(p) {
  const poschodia = h("div.poschodia"), mierka = h("div.priblizenie");
  const plan = h("section.podorys", {}, h("div.podorys-lista", {}, poschodia, mierka));
  let aktivne, zoom;
  function pribliz(n) {
    zoom = Math.max(1, Math.min(4, n));
    const {sirka, vyska} = aktivne.p;
    const w = sirka / zoom, h = vyska / zoom;
    aktivne.svg.setAttribute("viewBox", [(sirka-w)/2, (vyska-h)/2, w, h].join(" "));
    znak(plan, "data-priblizene", zoom > 1 ? "" : null);
  }
  for (const [napis, zmena] of [["−", -1], ["+", 1]])
    mierka.append(h("button", {type: "button", onclick: () => pribliz(zoom + zmena)}, napis));
  for (const pod of p) {
    const plocha = svg("svg", {class: "plan", "aria-label": pod.nazov});
    const cast = h("section.podlazie", {}, h("h2", {}, pod.nazov), plocha);
    const tl = h("button", {type: "button", "aria-label": pod.nazov, data: {podlazie: "podlazie-" + pod.id}, onclick() {
      if (aktivne) { aktivne.cast.classList.remove("aktivne"); znak(aktivne.tl, "aria-pressed", "false"); }
      aktivne = {cast, tl, svg: plocha, p: pod};
      cast.classList.add("aktivne");
      znak(tl, "aria-pressed", "true");
      pribliz(1);
    }}, pod.nazov);
    poschodia.append(tl);
    plan.append(cast);
    for (const i of pod.izby) {
      const izba = dom.popis.izby.find(x => x.id === i.id);
      if (!izba) continue;
      const a = svg("a", {href: "#", "data-panel": "m-" + i.id, "aria-label": izba.nazov},
        svg("path", {class: "plocha", d: i.cesta}),
        svg("text", {x: i.x, y: i.y}, izba.nazov),
        svg("text", {class: "teplota", x: i.x, y: +i.y + 16, "data-plan-teplota": i.id}));
      plocha.append(svg("g", {class: "miestnost"}, a));
    }
    for (const z of pod.znacky || []) {
      const v = prvok(z.id), izba = dom.popis.izby.find(i => i.id === z.izba);
      if (!v || !izba || !izba.prvky.includes(z.id)) continue;
      const svetlo = v.druh === "svetlo";
      const ik = ikona(v.ikona || (svetlo ? "ziarovka" : "zariadenie"));
      for (const k of ["x", "y"]) ik.setAttribute(k, "-10");
      for (const k of ["width", "height"]) ik.setAttribute(k, "20");
      plocha.append(svg("g", {class: "znacka", transform: "translate(" + z.x + " " + z.y + ")",
        "data-z": z.id, "data-meno": v.nazov, "data-izba-znacky": izba.nazov, "data-vrstva": svetlo ? "svetla" : v.druh},
        svg("a", {href: "#", "aria-label": v.nazov, "data-panel": "m-" + izba.id, "data-kamera": v.druh === "kamera" ? "" : null, "data-prepni": svetlo ? "" : null},
          svg("circle", {class: "kruh", r: 15}), ik)));
    }
    if (!aktivne) tl.click();
  }
  return plan;
}

export function mapaDomu(stena) {
  const el = h("section.mb", {hidden: true, "aria-label": "Mapa domácnosti"});
  let verzia, plan, poradie = 0;
  const smie = () => !stena && !!dom.popis?.poloha;
  async function nacitaj(kluc) {
    verzia = kluc;
    const moje = ++poradie;
    const o = await vybav("/app/dom.json?podorys=1");
    if (moje !== poradie || verzia !== kluc || !dom.popis || !el.isConnected) return;
    if (!o.ok || !Array.isArray(o.podlazia) || !o.podlazia.length || !o.podlazia.every(p => p.sirka > 0 && p.vyska > 0 && Array.isArray(p.izby)) || o.domacnost !== dom.popis.domacnost.id) {
      skry(el, true);
      stena?.vypadok(true);
      return;
    }
    plan = kresba(o.podlazia);
    el.replaceChildren(plan);
    skry(el, false);
    stena?.priprav(plan);
    ziva();
  }
  function ziva() {
    for (const t of plan.querySelectorAll("[data-plan-teplota]")) {
      const s = dom.stavy[t.dataset.planTeplota];
      text(t, s?.teplota == null ? "" : s.teplota + " °");
    }
    for (const g of plan.querySelectorAll(".znacka")) {
      const s = stav(g.dataset.z);
      g.classList.toggle("zap", !!s.zapnuty);
      g.classList.toggle("caka", !!s.caka);
    }
  }
  const najdi = id => [...plan.querySelectorAll(".znacka[data-z]")].find(g => g.dataset.z === id);
  const okno = znacky => otvor("skupina", znacky.map(g => ({id: g.dataset.z, meno: g.dataset.meno, izba: g.dataset.izbaZnacky, kamera: g.firstElementChild.hasAttribute("data-kamera"), panel: g.firstElementChild.dataset.panel.slice(2)})));
  const clenovia = g => g.dataset.clenovia ? g.dataset.clenovia.split(" ").map(najdi) : g.dataset.z ? [g] : [];
  function vDosahu(x, y) {
    const vidno = [...plan.querySelectorAll(".znacka")].filter(g => g.getClientRects().length).map(g => {
      const r = g.querySelector(".kruh").getBoundingClientRect();
      return {g, d: Math.hypot(r.left + r.width / 2 - x, r.top + r.height / 2 - y)};
    }), naj = Math.min(...vidno.map(b => b.d));
    return vidno.filter(b => b.d <= Math.min(34, naj + 12)).flatMap(b => clenovia(b.g));
  }

  // Ťuknutie patrí aplikácii: svetlo prepne, skupina, izba a kamera otvoria svoj panel. Skript mapy by hľadal panely portálu.
  let dotyk = null;  // kde sa prst položil, posunutie ani priblíženie mapy nie je ťuknutie
  el.addEventListener("pointerdown", u => { dotyk = {x: u.clientX, y: u.clientY, prst: u.pointerType === "touch"}; }, true);
  el.addEventListener("click", async u => {
    const ciel = u.target.closest("svg a");
    const a = stena && ciel?.cielIzby || ciel;
    if (!a || u.detail && dotyk && Math.hypot(u.clientX - dotyk.x, u.clientY - dotyk.y) > 8) return;
    u.preventDefault();
    u.stopPropagation();
    const g = a.parentNode, spolu = g.dataset.clenovia ? clenovia(g) : u.detail ? vDosahu(u.clientX, u.clientY) : [];
    if (spolu.length > 1) return okno(spolu);
    const id = g.dataset.z, p = id && prvok(id), s = id && stav(id), izba = a.dataset.panel.slice(2);
    if (a.hasAttribute("data-prepni") && p?.smie && s.dostupny && dom.ide) {
      if (s.caka && !s.dlho) return;  // povel je na ceste. Kým sa čaká na zariadenie, dá sa zopakovať.
      const zapnuty = prepnut(s);
      g.classList.add("caka");
      await vykonaj(id, zapnuty ? "zapni" : "vypni", null, {ocakavam: {zapnuty}, potvrdit: p.potvrdit});
      if (!stav(id).caka) g.classList.remove("caka");
    } else if (a.hasAttribute("data-kamera") && dom.popis.kamery) otvor("kamery");
    else if (stena && g.dataset.planIzba && (!a.dataset.panel.startsWith("m-") || !dom.popis.izby.some(i => i.id === izba && i.prvky.length)))
      stena.izba({plan: g.dataset.planIzba, nazov: a.dataset.menoPlanu});
    else if (dom.popis.izby.some(i => i.id === izba)) {
      if (stena && !id) stena.izba(izba); else otvor("izba", izba);
    }
  }, true);
  function koniec() {
    poradie++;
    verzia = plan = null;
    el.replaceChildren();
    skry(el, true);
  }
  return {el, smie, koniec, obnov() {
    const p = dom.popis;
    if (p?.podorys == null || !dom.ide) return koniec();
    const kluc = JSON.stringify([p.domacnost.id, p.podorys, p.spolocny?.povysenie?.id, p.relacia.prava]);
    if (kluc !== verzia) { koniec(); nacitaj(kluc); }
    else if (plan) ziva();
  }};
}

// Podklad vracia dom ako obrázok s hranicami výrezu. Body nikdy nie sú v adrese.
export function mapaOsob(klik, veta) {
  const miesto = h("div.ks-mapa", {hidden: true});
  let osoby = [], trasa = [], mapa, ciel;
  function znic() {
    osoby = trasa = [];
    mapa = ciel = null;
    miesto.replaceChildren();
    skry(miesto, true);
  }
  function kresli() {
    if (!mapa || !osoby.length) return znic();
    const {zapad, vychod, sever, juh, sirka, vyska} = mapa;
    const x = n => (n - zapad) * sirka / (vychod - zapad);
    const y = n => (sever - n) * vyska / (sever - juh);
    const obraz = svg("svg", {viewBox: [0, 0, sirka, vyska].join(" "), width: "100%", height: "100%"},
      svg("image", {href: "/app/mapa/podklad", width: sirka, height: vyska}));
    if (trasa.length) obraz.append(svg("polyline", {points: trasa.map(b => x(b[2]) + "," + y(b[1])).join(" "), stroke: "#169ca9", "stroke-width": 4, fill: "none"}));
    for (const o of osoby) {
      const bod = svg("a", {href: "#", "aria-label": o.meno + ", " + veta(o), transform: "translate(" + x(o.dlzka) + " " + y(o.sirka) + ")"},
        svg("circle", {r: ciel === o.osoba ? 15 : 10, fill: "#169ca9", stroke: "white"}),
        svg("text", {y: -18, "text-anchor": "middle", fill: "white", stroke: "black", "paint-order": "stroke"}, o.meno));
      bod.addEventListener("click", u => { u.preventDefault(); klik(o.osoba); });
      obraz.append(bod);
    }
    miesto.replaceChildren(obraz);
    skry(miesto, false);
  }
  return {miesto, prvky: [miesto], znic, get vidno() { return !!mapa; },
    ludia(data, potom) {
      const m = data.mapa;
      if (!(m?.sirka > 0 && m.vyska > 0 && m.vychod > m.zapad && m.sever > m.juh)) return znic();
      mapa = m;
      osoby = [...data.ludia, ...(data.ja.zapnute ? [data.ja] : [])].filter(o => o.stav !== "vypnute" && Number.isFinite(o.sirka) && Number.isFinite(o.dlzka));
      trasa = [];
      kresli();
      if (mapa) potom?.();
    },
    na(o) { ciel = o.osoba; kresli(); },
    trasa(body) { trasa = body; kresli(); }
  };
}
