// Písomný rozhovor s asistentkou. V telefóne pokračuje tam, kde skončil. Na stene začína každý odznova a po zavretí po ňom nič neostane.
import {h, ikona, skry} from "./zaklad.js";
import {asistentka, vybav} from "./spojenie.js";
import {OBSAH, odpocet} from "./panely.js";

const NAVRHY = ["Čo nás dnes čaká?", "Je doma všetko v poriadku?", "Aký film si dnes večer pozrieť?"];
// Odpoveď je obyčajný text. Značky zvýraznenia, ktoré v nej niekedy ostanú, by na obrazovke prekážali.
export const cisty = t => t.replace(/\*\*|__/g, "").replace(/^[ \t]*[*-][ \t]+/gm, "• ").trim();

OBSAH.kardea = () => {
  const stena = document.documentElement.dataset.forma === "stena", rozhovor = h("ol.r-rozhovor", {"aria-live": "polite"});
  const uvod = h("div.r-uvod", {}, h("p.p-veta", {}, "O čom sa porozprávame?"), h("div.rad", {}, NAVRHY.map(t => h("button.tl.male", {type: "button", onclick: () => spytaj(t)}, t))));
  const pole = h("textarea.n-pole", {rows: "1", maxlength: "1000", placeholder: "Napíšte správu", "aria-label": "Napíšte správu", enterkeyhint: "send", autocomplete: "off"});
  const posli = h("button.krok.r-posli", {"aria-label": "Odoslať"}, ikona("poslat"));
  const pata = h("form.r-pata", {onsubmit: u => { u.preventDefault(); spytaj(pole.value.trim()); }}, pole, posli);
  pole.addEventListener("keydown", u => { if (u.key === "Enter" && !u.shiftKey && !u.isComposing) { u.preventDefault(); pata.requestSubmit(); } });
  let nove = stena, caka = false;

  const hotova = t => h("p", {}, h("span.vidno-citacke", {}, asistentka() + ": "), cisty(t));
  function riadok(otazka, odpoved) {
    const el = h("li", {}, h("p.r-otazka", {}, h("span.vidno-citacke", {}, "Vy: "), otazka), h("div.r-odpoved", {}, odpoved));
    rozhovor.append(el);
    skry(uvod, true);
    return el;
  }
  // Nová otázka sa posunie hore, dlhá odpoveď sa tak číta od začiatku.
  const ukaz = el => { const telo = rozhovor.closest(".p-telo"); if (telo) telo.scrollTop += el.getBoundingClientRect().top - telo.getBoundingClientRect().top; };

  async function spytaj(otazka) {
    if (caka || !otazka) return pole.focus();
    caka = posli.disabled = true;
    pole.value = "";
    const el = riadok(otazka, h("p.r-pise", {role: "status"}, h("span.vidno-citacke", {}, asistentka() + " premýšľa"), h("i"), h("i"), h("i"))), miesto = el.lastChild;
    ukaz(el);
    const o = await vybav("/app/rozhovor", {otazka, ...(nove ? {nove: "1"} : {})}, 80000);
    caka = posli.disabled = false;
    if (o.ok && o.odpoved) { nove = false; miesto.replaceChildren(hotova(o.odpoved)); }
    else miesto.replaceChildren(h("p.r-chyba", {}, o.sprava || "Teraz neprišla odpoveď."), h("button.tl.male", {type: "button", onclick: () => { el.remove(); spytaj(otazka); }}, "Skúsiť znova"));
    ukaz(el);
    odpocet();
  }

  if (!stena) vybav("/app/rozhovor").then(o => {
    if (rozhovor.childElementCount) return;  // človek sa medzitým opýtal
    for (const [q, a] of o.rozhovor || []) riadok(q, hotova(a));
    if (rozhovor.lastChild) ukaz(rozhovor.lastChild);
  });
  return {nadpis: asistentka(), obrazok: "kardea", necinnost: 180000, deti: [uvod, rozhovor], pata, potom: () => { if (!stena) pole.focus(); }};
};
