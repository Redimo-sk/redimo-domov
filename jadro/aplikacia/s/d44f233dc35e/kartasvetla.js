// Karta svetla: Biela, Farba, Scény a Hudba.
// Čo svetlo vie a čo dom práve ponúka, posiela server v poli `svetlo`. Nový režim sa preto ukáže sám, tu sa nič nevymenúva.
import {h, text, znak, aria, skry} from "./zaklad.js";
import {dom, stav, prvok} from "./spojenie.js";
import {OBSAH, farebne, sleduj, vykonaj, otvor, spat, svetlo} from "./panely.js";

const ZALOZKY = [["biela", "Biela"], ["farba", "Farba"], ["scena", "Scény"], ["hudba", "Hudba"]], DRZI_MS = 8000;
const teplota = k => k <= 3300 ? "teplá" : k >= 5000 ? "studená" : "neutrálna";
const kelviny = k => teplota(k) + ", " + Math.floor(k / 1000) + "\u00a0" + String(k % 1000).padStart(3, "0") + "\u00a0K";
const hsl = (odtien, sytost) => "hsl(" + odtien + ",100%," + (100 - sytost / 2) + "%)";
const nemeni = {biela: null, farba: null, rezim: null, odtien: null};  // svetlo robí vždy len jedno z toho

function ukazka(farby) {
  const el = h("i.k-ukazka", {"aria-hidden": "true"}), f = farby.filter(x => /^#[0-9a-f]{6}$/i.test(x));
  if (f.length) el.style.background = f.length > 1 ? "conic-gradient(" + [...f, f[0]].join(",") + ")" : f[0];
  return el;
}

/* Čím svetlo práve svieti: [slovo, farby bodky]. Kým nesvieti alebo žiarovky nie sú rovnaké, netvrdí nič. */
function cim(p, s) {
  if (!s.zapnuty) return ["", []];
  const r = p.svetlo.rezimy.find(x => x.id === s.rezim);
  if (r) return [r.nazov, r.farby];
  if (s.farba) return ["farba", ["#ff4d4d", "#ffe14d", "#3ecf5b", "#4d7dff", "#a64dff"]];
  return s.biela ? [teplota(s.biela) + " biela", [s.biela <= 3300 ? "#ffcb8a" : s.biela >= 5000 ? "#d3e6ff" : "#fff3e2"]] : ["", []];
}

/* Tlačidlo na karte svetla. Všetko naraz by kartu v miestnosti roztiahlo, preto má svetlo vlastný panel. */
farebne.vstup = id => {
  const p = prvok(id), nazov = p.svetlo.farba ? "Farby a scény" : p.svetlo.biela ? "Biela" : "Scény", ako = h("span.k-ako");
  const tl = h("button.farba.k-vstup", {type: "button", onclick: () => { otvorena = null; otvor("svetlo", id); }}, h("span.k-nazov", {}, nazov), ako);
  return sleduj(tl, () => {
    const [slovo, farby] = cim(p, stav(id));
    if (tl.podpis === slovo) return;
    tl.podpis = slovo;
    ako.replaceChildren(...(slovo ? [ukazka(farby), slovo] : []));
    tl.setAttribute("aria-label", nazov + " – " + p.nazov + (slovo ? ", teraz " + slovo : ""));
  });
};

const ide = (p, s) => s.dostupny && p.smie && dom.ide, ziarovky = (p, s) => ide(p, s) && s.odtien_ide !== false;
function cakaNaZiarovky(id) {
  const el = h("p.poznamka", {}, "Bielu a farbu zvolíte, keď svetlo svieti a jeho žiarovky sa ozvú.");
  return sleduj(el, () => skry(el, stav(id).odtien_ide !== false));
}

function biela(id, p) {
  const {biela: [od, po], krok_bielej: krok = 100} = p.svetlo, vystup = h("output"), pole = h("input.k-biela", {type: "range", min: od, max: po, step: krok, "aria-label": "Teplota bielej"});
  let drzi = 0;
  const posli = async n => {
    drzi = Date.now() + DRZI_MS;
    pole.value = n;
    text(vystup, kelviny(n));
    await vykonaj(id, "biela", n, {ocakavam: {...nemeni, zapnuty: true, biela: n, zalozka: "biela"}});
    drzi = 0;
  };
  pole.addEventListener("input", () => { drzi = Date.now() + DRZI_MS; text(vystup, kelviny(+pole.value)); });
  pole.addEventListener("change", () => posli(+pole.value));
  const rychle = dom.popis.odtiene.biele.filter(b => b.kelvin >= od && b.kelvin <= po).map(b => h("button.volba", {type: "button", data: {n: b.kelvin}, onclick: () => posli(b.kelvin)}, b.nazov));
  return sleduj(h("div.k-cast", {}, cakaNaZiarovky(id), h("div.posuvnik", {}, pole, vystup), h("div.volby", {role: "group", "aria-label": "Rýchla voľba bielej"}, rychle)), () => {
    const s = stav(id), mozem = ziarovky(p, s);
    pole.disabled = !mozem;
    rychle.forEach(t => { t.disabled = !mozem; aria(t, "pressed", s.biela === +t.dataset.n); });
    if (Date.now() < drzi) return;
    if (s.biela) pole.value = s.biela;
    text(vystup, s.biela ? kelviny(s.biela) : "");
  });
}

// Koleso farieb je ako na portáli a v aplikácii výrobcu: červená vpravo, odtiene proti smeru hodín. Klávesnica a čítačka majú namiesto neho posuvník.
function farba(id, p) {
  const stred = h("i.k-stred"), bod = h("i.k-bod"), rameno = h("i.k-rameno", {}, bod), koleso = h("div.k-koleso", {"aria-hidden": "true"}, stred, rameno), vystup = h("output");
  const odtien = h("input.k-odtien", {type: "range", min: 0, max: 359, step: 1, "aria-label": "Odtieň"}), sytost = h("input.k-sytost", {type: "range", min: 0, max: 100, step: 1, "aria-label": "Sýtosť"});
  let drzi = 0, prst = null, nakreslene = "";
  const kresli = (o, s) => {
    if (nakreslene === o + "," + s) return;
    nakreslene = o + "," + s;
    odtien.value = o; sytost.value = s;
    rameno.style.transform = "rotate(" + -o + "deg)";
    bod.style.background = hsl(o, 100);
    stred.style.background = hsl(o, s);
    sytost.style.setProperty("--farba", hsl(o, 100));
    text(vystup, s + " %");
  };
  const menim = (o, s) => { drzi = Date.now() + DRZI_MS; kresli(o, s); };
  const posli = async (o, s) => {
    menim(o, s);
    await vykonaj(id, "farba", o + "," + s, {ocakavam: {...nemeni, zapnuty: true, farba: [o, s], zalozka: "farba"}});
    drzi = 0;
  };
  for (const pole of [odtien, sytost]) {
    pole.addEventListener("input", () => menim(+odtien.value, +sytost.value));
    pole.addEventListener("change", () => posli(+odtien.value, +sytost.value));
  }
  const podPrstom = u => {
    const r = koleso.getBoundingClientRect(), x = u.clientX - r.left - r.width / 2, y = u.clientY - r.top - r.height / 2;
    return [(720 - Math.round(Math.atan2(y, x) * 180 / Math.PI)) % 360, 2 * Math.hypot(x, y) / r.width];
  };
  const bezFarby = () => +sytost.value < 10 ? 100 : +sytost.value;  // na skoro bielej by výber odtieňa nebolo vidno
  koleso.addEventListener("pointerdown", u => {
    const [o, dialka] = podPrstom(u);
    if (prst !== null || u.button || odtien.disabled || dialka < .5 || dialka > 1.1) return;
    prst = u.pointerId;
    koleso.setPointerCapture(prst);
    menim(o, bezFarby());
  });
  koleso.addEventListener("pointermove", u => { if (u.pointerId === prst) menim(podPrstom(u)[0], +sytost.value); });
  koleso.addEventListener("pointerup", u => { if (u.pointerId === prst) { prst = null; posli(+odtien.value, +sytost.value); } });
  koleso.addEventListener("pointercancel", u => { if (u.pointerId === prst) { prst = null; drzi = 0; } });
  const rychle = dom.popis.odtiene.farby.map(f => h("button.odtien", {type: "button", "aria-label": f.nazov, title: f.nazov, data: {odtien: f.id, n: f.uhol}, onclick: () => posli(f.uhol, 100)}));
  kresli(0, 100);
  return sleduj(h("div.k-cast.k-farba", {}, cakaNaZiarovky(id), odtien, koleso, h("div.k-vedla", {}, h("div.k-popis", {}, h("span", {"aria-hidden": "true"}, "Sýtosť"), h("div.posuvnik", {}, sytost, vystup)),
    h("div.odtiene", {role: "group", "aria-label": "Rýchla voľba farby"}, rychle))), () => {
    const s = stav(id), mozem = ziarovky(p, s);
    for (const el of [odtien, sytost, ...rychle]) el.disabled = !mozem;
    znak(koleso, "data-stoji", mozem ? null : "");
    rychle.forEach(t => aria(t, "pressed", !!s.farba && s.farba[0] === +t.dataset.n && s.farba[1] > 94));
    if (s.farba && prst === null && Date.now() >= drzi) kresli(...s.farba);
  });
}

function rezimy(id, p, skupina) {
  const moje = p.svetlo.rezimy.filter(r => r.skupina === skupina), rozne = new Set(moje.map(r => r.farby.join())).size > 1, opis = h("p.poznamka");  // svetielka majú jednu farbu, krúžok by nič nepovedal
  const tlacidla = moje.map(r => h("button.k-scena", {type: "button", title: r.popis, data: {id: r.id}, onclick: () => vykonaj(id, "rezim", r.id, {oznam: !stav(id).zapnuty, ocakavam: {...nemeni, zapnuty: true, rezim: r.id, zalozka: skupina}})},
    rozne && ukazka(r.farby), h("span", {}, r.nazov)));
  const koniec = p.svetlo.vypnut && h("button.tl.male", {type: "button", onclick: () => vykonaj(id, "rezim", "ziadny")}, skupina === "scena" ? "Vypnúť scénu" : "Vypnúť");
  const pustit = skupina === "hudba" && dom.popis.hudba && h("button.tl.male", {type: "button", onclick: () => otvor("hudba")}, "Otvoriť hudbu");
  return sleduj(h("div.k-cast", {}, opis, h("div.k-sceny", {role: "group", "aria-label": skupina === "scena" ? "Scény" : "Podľa hudby"}, tlacidla), h("div.rad", {}, koniec, pustit)), () => {
    const s = stav(id), nehra = skupina === "hudba" && s.hudba_ide === false, bezi = moje.find(r => r.id === s.rezim);
    tlacidla.forEach(t => { aria(t, "pressed", s.rezim === t.dataset.id); t.disabled = !ide(p, s) || nehra; });
    text(opis, nehra ? "Najprv pustite hudbu. Svetlo sa mení podľa skladby, ktorá práve hrá." : bezi ? bezi.popis : "");
    skry(opis, !opis.textContent);
    if (koniec) { skry(koniec, !bezi); koniec.disabled = !ide(p, s); }
    if (pustit) skry(pustit, !nehra);
  });
}

let otvorena = null;  // [svetlo, záložka], ktorú si človek otvoril. Prežije novú ponuku režimov, nové otvorenie panela začne tým, čím svetlo svieti.
OBSAH.svetlo = chcem => {
  const id = [chcem, ...Object.keys(dom.popis.prvky)].find(k => dom.popis.prvky[k]?.svetlo);  // svetlo medzitým mohlo z domu zmiznúť
  if (!id) return {nadpis: "Svetlo", obrazok: "ziarovka", vpravo: spat(), deti: [h("p.poznamka", {}, "Žiadne svetlo teraz farby ani scény neponúka.")]};
  const p = prvok(id), v = p.svetlo, casti = {};
  if (v.biela) casti.biela = biela(id, p);
  if (v.farba) casti.farba = farba(id, p);
  for (const k of ["scena", "hudba"]) if (v.rezimy.some(r => r.skupina === k)) casti[k] = rezimy(id, p, k);
  const mam = ZALOZKY.filter(([k]) => casti[k]), kluce = mam.map(([k]) => k), chcena = otvorena && otvorena[0] === id ? otvorena[1] : stav(id).zalozka;
  const tlacidla = mam.map(([k, nazov]) => h("button.k-zalozka", {type: "button", role: "tab", id: "kz-" + k, "aria-controls": "kc-" + k, data: {k}, onclick: () => { otvorena = [id, k]; ukaz(k); }}, nazov));
  const ukaz = k => {
    tlacidla.forEach(t => { aria(t, "selected", t.dataset.k === k); t.setAttribute("tabindex", t.dataset.k === k ? "0" : "-1"); });
    for (const x of kluce) skry(casti[x], x !== k);
  };
  for (const [k] of mam) for (const [meno, hodnota] of [["id", "kc-" + k], ["role", "tabpanel"], ["aria-labelledby", "kz-" + k]]) casti[k].setAttribute(meno, hodnota);
  const lista = h("div.k-zalozky", {role: "tablist", "aria-label": "Ako má svietiť", onkeydown: u => {
    const kam = {ArrowRight: 1, ArrowLeft: -1}[u.key], teraz = tlacidla.indexOf(u.target);
    if (!kam || teraz < 0) return;
    u.preventDefault();
    const t = tlacidla[(teraz + kam + tlacidla.length) % tlacidla.length];
    t.click();
    t.focus();
  }}, tlacidla);
  ukaz(kluce.includes(chcena) ? chcena : kluce[0]);
  return {nadpis: p.nazov, obrazok: "ziarovka", vpravo: spat(), deti: [h("div", {}, svetlo(id, true)), sleduj(lista, () => tlacidla.forEach(t => znak(t, "data-svieti", stav(id).zalozka === t.dataset.k ? "" : null))), ...kluce.map(k => casti[k])]};
};
