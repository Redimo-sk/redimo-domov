// Beh na pozadí v telefóne s aplikáciou pre Android: dom vie, kedy človek prišiel a odišiel, a jeho správy prídu hneď aj bez Googlu. Polohu nezisťuje, stačí domáca Wi-Fi.
// Zapína sa v telefóne, ktorého sa to týka. Prehliadač na pozadí bežať nevie, preto v ňom nič z tohto nie je.
import {h, ikona, text, aria, znak, skry} from "./zaklad.js";
import {dom, vybav} from "./spojenie.js";
import {povedz} from "./panely.js";

const OBAL = globalThis.Obal, NIE = "app-pozadie-nie", POKOJ = 30 * 864e5;
const cely = () => { try { return JSON.parse(OBAL.stav()); } catch { return {}; } };
/* Stav obalu, null, keď tu beh na pozadí nie je: prehliadač, tablet na stene, starší obal alebo človek, ktorý na to nemá právo. */
const stav = () => { const s = OBAL && OBAL.pozadie && dom.popis?.pozadie && !dom.popis.spolocny?.tablet ? cely() : {}; return s.telefon ? s : null; };
/* Správy z domu vie len novší obal a dostane ich len ten, kto smie mať upozornenia. */
export const osobneSpravy = () => !!dom.popis?.upozornenia && !dom.popis.spolocny?.tablet;
const vieSpravy = () => !!(OBAL && OBAL.spravy && typeof dom.popis?.pozadie_spravy === "boolean");
export function popisSprav(hlavna) {
  if (dom.popis?.domacnost?.hlavna && dom.popis.kriticke_spravy) return hlavna;
  const druhy = dom.popis?.strazene_druhy;
  const stav = dom.popis?.stav_snimacov;
  if (!druhy?.length) return stav || "Na webe si môžete poslať skúšobné upozornenie. Správy o úniku vody a poplachu z tejto domácnosti zatiaľ nechodia.";
  const tvary = {voda: "úniku vody", dym: "dyme", plyn: "plyne", oxid: "oxide uhoľnatom", poplach: "poplachu"};
  const zoznam = druhy.map(x => tvary[x]).join(", ").replace(/, ([^,]+)$/, " a $1");
  return "Z tejto domácnosti vám prídu správy o " + zoznam + "." +
    (stav ? " " + stav : druhy.includes("voda") ? "" : " Únik vody tu nemá čo zistiť, nemáme tu priradený funkčný snímač.");
}
const zapamataj = o => { if (dom.popis && o.spravy !== undefined) dom.popis.pozadie_spravy = o.spravy === true; };

async function prepni(ano, soSpravami = false, lenPoloha = false) {
  if (!ano) OBAL.pozadie("");  // telefón prestane hneď, aj keď sa o tom dom dozvie neskôr
  const o = lenPoloha ? await vybav("/app/pozadie", {akcia: "zapni", ucel: "poloha", id: cely().id})
    : await vybav("/app/pozadie", {akcia: ano ? "zapni" : "vypni", id: cely().id});
  zapamataj(o);
  if (!o.ok) povedz(o.sprava, true);
  else if (ano && o.kluc) {
    OBAL.pozadie(o.kluc);
    if (!soSpravami) return true;
    if (soSpravami && !o.spravy && vieSpravy()) await prepniSpravy(true);
  }
}
async function prepniSpravy(ano) {
  const o = await vybav("/app/pozadie", {akcia: "spravy", hodnota: ano ? "1" : "0", id: cely().id});
  zapamataj(o);
  if (!o.ok) povedz(o.sprava, true);
  else if (ano) OBAL.spravy();
}
/* Celý text správy pošle dom, len kým je odomknutá práve táto aplikácia. Po novom prihlásení mu preto treba raz povedať, že telefón je stále ten istý. */
let pripomenute = false;
function pripomen(s) {
  if (pripomenute || !dom.ide || !s || !s.pozadie || !vieSpravy() || !dom.popis.pozadie_spravy) return;
  pripomenute = true;
  vybav("/app/pozadie", {akcia: "spravy", hodnota: "1", id: s.id}).then(zapamataj);
}
/* Zdieľanie polohy potrebuje bežiacu aplikáciu, preto si ju človek zapne jedným ťuknutím spolu s ním. Príchod a odchod sa tým nezapne, má vlastný súhlas. */
export const zapni = () => cely().pozadie ? Promise.resolve(true) : prepni(true, false, true);
/* Pred odhlásením: tento telefón sa za človeka už hlásiť nesmie. */
export const skonci = () => stav()?.pozadie ? prepni(false) : Promise.resolve();

export function dlazdica() {
  if (!stav()) return null;
  const napis = h("span.d-stav"), tl = h("button.d-hlavne", {type: "button", role: "switch", onclick: async () => {
    if (tl.disabled) return;
    tl.disabled = true;
    await prepni(tl.getAttribute("aria-checked") !== "true");
    tl.disabled = false;
  }}, ikona("domov"), h("span.d-text", {}, h("span.d-nazov", {}, "Beh na pozadí"), napis, h("span.d-popis", {}, dom.popis.domacnost?.hlavna === false ? "Zdieľanie polohy sa zapína osobitne." : "Dom vie, kedy ste prišli a odišli. Polohu nesleduje, stačí domáca Wi-Fi.")));
  const povol = h("div.rad", {}, h("button.tl.male", {type: "button", onclick: () => OBAL.nastavenia?.("bateria")}, "Povoliť aj v noci"));
  const napisSprav = h("span.d-stav"), spravy = h("button.d-hlavne", {type: "button", role: "switch", onclick: async () => {
    if (spravy.disabled) return;
    spravy.disabled = true;
    await prepniSpravy(spravy.getAttribute("aria-checked") !== "true");
    spravy.disabled = false;
    obnov();
  }}, ikona("zvoncek"), h("span.d-text", {}, h("span.d-nazov", {}, "Správy z domu"), napisSprav, h("span.d-popis", {}, popisSprav("Únik vody, poplach a pripomienky prídu hneď, aj bez služby Google."))));
  const oznamy = h("div.rad", {}, h("button.tl.male", {type: "button", onclick: () => OBAL.nastavenia?.("oznamenia")}, "Povoliť oznámenia")), el = h("div.dlazdica", {}, tl, povol, spravy, oznamy);
  const obnov = () => {
    const s = stav() || {};
    aria(tl, "checked", s.pozadie);
    znak(el, "data-zap", s.pozadie ? "" : null);
    text(napis, !s.pozadie ? "vypnutý" : s.setri ? "zapnutý, Android ho však v noci uspáva" : "zapnutý");
    skry(povol, !s.pozadie || !s.setri);
    const mozno = !!s.pozadie && vieSpravy(), idu = mozno && dom.popis.pozadie_spravy === true, neukaze = idu && s.oznamy === false;
    skry(spravy, !mozno);
    aria(spravy, "checked", idu);
    text(napisSprav, !idu ? "vypnuté" : neukaze ? "zapnuté, Android ich však neukáže" : "zapnuté");
    skry(oznamy, !neukaze);
  };
  el.obnov = obnov;  // stav mení aj Android, zavolá to ten, kto dlaždicu ukázal
  obnov();
  return el;
}

/* Karta na úvodnej obrazovke. Kto povie „Teraz nie“, toho sa mesiac nepýta, zapnúť sa to dá kedykoľvek v časti Dom. */
export function ponuka(pocka = () => false) {
  let nie = 0;
  try { nie = +localStorage.getItem(NIE) || 0; } catch { /* bez úložiska sa opýta aj nabudúce */ }
  const popis = h("p");
  const el = h("section.m-ponuka", {hidden: true, "aria-label": "Beh na pozadí"}, popis,
    h("div.rad", {}, h("button.tl.hlavne", {type: "button", onclick: () => prepni(true, true)}, "Zapnúť"), h("button.tl", {type: "button", onclick: () => {
      nie = Date.now() + POKOJ;
      try { localStorage.setItem(NIE, nie); } catch { /* platí do zatvorenia */ }
      obnov();
    }}, "Teraz nie")));
  const obnov = () => {
    const s = stav();
    pripomen(s);
    skry(el, !s || s.pozadie || Date.now() < nie || pocka());
    if (!s || s.pozadie) return;
    const otazka = vieSpravy() ? "Zapnúť beh na pozadí aj príjem správ?" : "Zapnúť beh aplikácie na pozadí?";
    const uvod = dom.popis.domacnost?.hlavna === false ? otazka : "Aplikácia na pozadí ohlási príchod aj odchod.";
    const spravy = vieSpravy() ? " " + popisSprav("Zapnú sa aj správy z domácnosti.") : "";
    text(popis, uvod + spravy + (s.kanalPozadia ? "" : " Zdieľanie polohy sa zapína osobitne."));
  };
  addEventListener("app-obal", obnov);
  return {el, obnov};
}
