// Písomný rozhovor s asistentkou. V telefóne pokračuje tam, kde skončil. Na stene začína každý odznova a po zavretí po ňom nič neostane.
import {h, ikona, skry} from "./zaklad.js";
import {mikrofon, daSaHovorit} from "./mikrofon.js";
import {priebehDomu} from "./priebehdomu.js";
import {asistentka, dom, vybav, beh} from "./spojenie.js";
import {OBSAH, odpocet, spytajSa} from "./panely.js";

const NAVRHY = ["Čo nás dnes čaká?", "Je doma všetko v poriadku?", "Aký film si dnes večer pozrieť?"];
// Odpoveď je obyčajný text. Značky zvýraznenia, ktoré v nej niekedy ostanú, by na obrazovke prekážali.
export const cisty = t => t.replace(/\*\*|__/g, "").replace(/^[ \t]*[*-][ \t]+/gm, "• ").trim();

OBSAH.rozhovor = () => {
  const stena = document.documentElement.dataset.forma === "stena", rozhovor = h("ol.r-rozhovor", {"aria-live": "polite"});
  const uvod = h("div.r-uvod", {}, h("p.p-veta", {}, "O čom sa porozprávame?"), h("div.rad", {}, NAVRHY.map(t => h("button.tl.male", {type: "button", onclick: () => spytaj(t)}, t))));
  const pole = h("textarea.n-pole", {rows: "1", maxlength: "1000", placeholder: "Napíšte správu", "aria-label": "Napíšte správu", enterkeyhint: "send", autocomplete: "off"});
  const posli = h("button.krok.r-posli", {"aria-label": "Odoslať"}, ikona("poslat"));
  const popis = dom.popis;
  const hlas = daSaHovorit() ? mikrofon(pole, posli, veta => spytaj(veta, true)) : null;
  const telo = () => priebeh.el.closest(".p-telo");
  const priebeh = popis.priebeh && !stena ? priebehDomu({
    citaj: dotaz => vybav("/app/dom.json?" + new URLSearchParams({priebeh: "1", ...dotaz})),
    jeDole: () => { const t = telo(); return !t || t.scrollHeight - t.scrollTop - t.clientHeight < 160; },
    naKoniec: () => { const t = telo(); if (t) t.scrollTop = t.scrollHeight; },
  }) : null;
  const pata = h("form.r-pata", {onsubmit: u => { u.preventDefault(); spytaj(pole.value.trim()); }}, hlas?.sprava, pole, hlas?.miesto, hlas?.tlacidlo, posli);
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

  async function spytaj(otazka, zvuk = false, popisVety = otazka) {
    if (caka || !otazka) return pole.focus();
    caka = posli.disabled = true;
    if (hlas) { hlas.zrus(); hlas.tlacidlo.disabled = true; }
    if (pole.value.trim() === otazka) pole.value = "";
    const hotovo = priebeh?.pridaj(popisVety, "aplikácia", popis.relacia.meno || "Vy");
    const el = riadok(popisVety, h("p.r-pise", {role: "status"}, h("span.vidno-citacke", {}, asistentka() + " premýšľa"), h("i"), h("i"), h("i"))), miesto = el.lastChild;
    ukaz(el);
    let o = await vybav("/app/rozhovor", {otazka, ...(zvuk ? {hlas: "1"} : {}), ...(nove ? {nove: "1"} : {})}, 80000);
    if (!pata.isConnected || dom.popis !== popis) return;
    if (o.otazka && o.potvrdenie && popis.rozhovor_povely) {
      const od = beh(), volba = await spytajSa(o.otazka) ? "ano" : "nie";
      if (!pata.isConnected || dom.popis !== popis) return;
      o = beh() - od >= 60000 ? {ok: false, sprava: "Čas na potvrdenie uplynul."}
        : await vybav("/app/rozhovor", {potvrdenie: o.potvrdenie, volba}, 80000);
    }
    if (!pata.isConnected || dom.popis !== popis) return;
    caka = posli.disabled = false;
    if (hlas) hlas.tlacidlo.disabled = false;
    if (!o.ok && !pole.value) pole.value = otazka;
    if (hotovo) return hotovo(o.odpoved || o.sprava || "Teraz neprišla odpoveď.", o.zaznam);
    if (o.ok && o.odpoved) { nove = false; miesto.replaceChildren(hotova(o.odpoved)); }
    else miesto.replaceChildren(h("p.r-chyba", {}, o.odpoved || o.sprava || "Teraz neprišla odpoveď."), h("button.tl.male", {type: "button", onclick: () => { el.remove(); spytaj(otazka, zvuk, popisVety); }}, "Skúsiť znova"));
    ukaz(el);
    odpocet();
  }

  const filmy = h("div.rad");
  if (!stena) vybav("/app/rozhovor").then(o => {
    if (rozhovor.childElementCount) return;  // človek sa medzitým opýtal
    for (const t of o.filmy || []) {
      filmy.append(h("button.tl.male", {type: "button", onclick: () => spytaj("Pusti výber " + t.id, false, "Pusti " + t.nazov)}, t.skupina + " · " + t.nazov));
    }
    if (priebeh) return;
    for (const [q, a] of o.rozhovor || []) riadok(q, hotova(a));
    if (rozhovor.lastChild) ukaz(rozhovor.lastChild);
  });
  return {nadpis: asistentka(), obrazok: "rozhovor", necinnost: 180000, deti: [filmy, ...(priebeh ? [priebeh.el] : [uvod, rozhovor]),
    h("p.poznamka", {}, "Text môže dostať poskytovateľ umelej inteligencie, ktorého si domácnosť zvolila." +
      (priebeh ? " Rozhovor uvidia aj oprávnení dospelí v domácnosti." : ""))],
    pata, potom: () => { priebeh?.spusti(); if (!stena) pole.focus(); },
    koniec: () => { hlas?.zrus(); priebeh?.zastav(); }};
};
