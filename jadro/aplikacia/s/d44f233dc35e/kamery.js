// Kamery zvolenej domácnosti. Snímky idú z portálu po jednej a kreslia sa do plátna, takže sa nikde neukladajú. Kameru na batériu zobudí len ťuknutie.
import {h, ikona, text, skry, zoznam, hodiny} from "./zaklad.js";
import {dom, vybav, teraz} from "./spojenie.js";
import {OBSAH, stranka} from "./panely.js";

const OBNOV_MS = 15000, ZIVE_MS = 4000, ZIVYCH = 45;  // živý obraz sa po troch minútach zastaví, aby nezaťažoval kamery
const pauza = ms => new Promise(r => setTimeout(r, ms));

async function snimka(k, dlazdica) {
  for (let pokus = 0; pokus < 4; pokus++) {
    const o = await fetch(k.obraz + (dlazdica ? "" : "?t=" + Date.now()), {cache: "no-store", headers: dlazdica ? {"X-Dlazdica": "1"} : {}});
    if (o.ok) return createImageBitmap(await o.blob());
    if (o.status !== 429) break;
    await pauza(1000 * Math.min(5, +o.headers.get("Retry-After") || 1));  // portál práve sťahuje inú snímku
  }
  throw new Error("bez obrazu");
}
function nakresli(platno, obraz) {
  platno.width = obraz.width;
  platno.height = obraz.height;
  platno.getContext("2d").drawImage(obraz, 0, 0);
  obraz.close();
  platno.hidden = false;
}

// ------------------------------------------------------------ jedna kamera cez celú obrazovku
const platno = h("canvas", {role: "img"}), sprava = h("p.ob-caka"), popis = h("p", {id: "kamera-text"}), zaznamy = h("a.tl", {}, "Záznamy"), dalej = h("button.tl", {type: "button", hidden: true, onclick: () => pust()}, "Pokračovať");
const okno = h("dialog.navsteva", {"aria-labelledby": "kamera-text"}, h("div.ob-ram", {}, sprava, platno), h("div.ob-pata", {}, popis, h("div.rad", {}, dalej, zaznamy, h("button.tl.hlavne", {type: "button", onclick: () => okno.close()}, "Zavrieť"))));
document.body.append(okno);
let beh = 0, ukazana = null;
okno.addEventListener("close", () => { beh++; platno.width = 0; });

async function pust() {
  const moj = ++beh, k = ukazana;
  skry(dalej, true);
  for (let i = 0, zle = 0; moj === beh && i < (k.bateria ? 1 : ZIVYCH); i++) {
    if (!document.hidden) {
      try { const o = await snimka(k); if (moj !== beh) return o.close(); nakresli(platno, o); zle = 0; text(popis, k.nazov + ", " + hodiny(teraz())); }
      catch { if (++zle > 1 || k.bateria) { text(sprava, "Kamera teraz neposiela obraz."); break; } }
    }
    await pauza(ZIVE_MS);
  }
  if (moj === beh) skry(dalej, false);
}
function otvorKameru(k) {
  ukazana = k;
  platno.hidden = true;
  platno.setAttribute("aria-label", "Obraz z kamery " + k.nazov);
  text(sprava, k.bateria ? "Budím kameru…" : "Obraz sa načítava…");
  text(popis, k.nazov);
  zaznamy.href = k.stranka;
  skry(zaznamy, !k.stranka || !stranka("/kamery"));
  okno.showModal();
  pust();
}

// ------------------------------------------------------------ mriežka
/* {el, obnov}. `obnov` volá, kto ju má na obrazovke; po zmiznutí z nej sa sťahovanie zastaví samo. */
export function mriezka() {
  const el = h("div.k-kamery"), ziadne = h("p.poznamka", {}, "Načítavam kamery…"), nejdu = h("ul.k-nejdu"), cela = h("div.k-cela", {}, ziadne, el, nejdu), platna = new Map();
  let kedy = 0, ide = false;
  async function obnov() {
    if (!dom.popis?.kamery || ide || !dom.ide || Date.now() - kedy < OBNOV_MS || document.hidden) return;
    ide = true;
    try {
      const o = await vybav("/app/kamery"), idu = (o.kamery || []).filter(k => k.ide && k.obraz), mimo = (o.kamery || []).filter(k => !k.ide || !k.obraz),  // server smie poslať aj len stav bez obrazu
        domy = new Set((o.kamery || []).map(k => k.dom)).size;
      text(ziadne, o.ok ? "V tejto domácnosti nie sú kamery." : o.sprava);
      skry(ziadne, o.ok && o.kamery.length);
      zoznam(el, idu, k => {
        const p = h("canvas", {hidden: true, "aria-hidden": "true"});
        platna.set(k.obraz, p);
        return h("button.k-kamera", {type: "button", onclick: () => otvorKameru(k)}, h("span.k-obraz", {}, p, k.bateria && h("span.k-popis", {}, "Na batériu, ťuknite pre obraz")), h("span.k-meno", {}, k.nazov + (domy > 1 ? ", " + k.dom : "")));
      });
      zoznam(nejdu, mimo, k => h("li", {}, ikona("kamera"), h("span", {}, h("strong", {}, k.nazov), domy > 1 && ", " + k.dom, h("small", {}, k.stav || "neodpovedá"))));
      for (const k of idu) if (!k.bateria && el.isConnected) try { nakresli(platna.get(k.obraz), await snimka(k, true)); } catch { /* ostane predošlý obraz */ }
    } finally { ide = false; kedy = Date.now(); }
  }
  return {el: cela, obnov};
}

OBSAH.kamery = () => {
  const m = mriezka(), tik = setInterval(() => { if (m.el.isConnected) m.obnov(); else clearInterval(tik); }, 1000);
  return {nadpis: "Kamery", obrazok: "kamera", necinnost: 180000, deti: [m.el], potom: m.obnov};
};
export const kameraJeOtvorena = () => okno.open;
export const zavriKameru = () => { if (okno.open) okno.close(); };  // zavretím sa posledný obraz aj zahodí
