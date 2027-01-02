// Toto zariadenie: aplikácia na ploche a upozornenia. Patria telefónu, stena všetko povie sama na obrazovke.
import {h, ikona, text, aria, skry} from "./zaklad.js";
import {dom, vybav} from "./spojenie.js";
import {zariadenie, povedz, volba, zavri, otvor} from "./panely.js";
import * as pozadie from "./behnapozadi.js";

const INSTALACIA = globalThis.RedimoInstalacia;  // instaluj.js: karta s ponukou sa ukáže sama, tu sa k nej dá kedykoľvek vrátiť
const naPloche = () => matchMedia("(display-mode: standalone), (display-mode: fullscreen)").matches || navigator.standalone === true;
const APPLE = /iPhone|iPad/.test(navigator.userAgent) || navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1;
const VIE = "serviceWorker" in navigator && "PushManager" in globalThis && "Notification" in globalThis;
const bajty = b64 => Uint8Array.from(atob(b64.replace(/-/g, "+").replace(/_/g, "/")), z => z.charCodeAt(0));
const odberz = async rozsah => (await navigator.serviceWorker.getRegistration(rozsah))?.pushManager.getSubscription();

// Služba upozornení je mimo domu. Keď sa jej telefón nedovolá, prepínač nesmie ostať visieť.
const najviac = (slub, ms) => Promise.race([slub, new Promise((_, x) => setTimeout(() => x(new Error("neskoro")), ms))]);

async function zapni() {
  if (await Notification.requestPermission() !== "granted") return "Upozornenia sú pre túto aplikáciu v telefóne vypnuté. Povoľte ich, prosím, v nastaveniach.";
  const {pushManager} = await navigator.serviceWorker.getRegistration("/app/");
  // Odber z inej inštalácie domu má iný kľúč a dom by mu nič nedoručil.
  const stary = await pushManager.getSubscription();
  if (stary) await stary.unsubscribe();
  let odber;
  try { odber = await najviac(pushManager.subscribe({userVisibleOnly: true, applicationServerKey: bajty(dom.popis.upozornenia)}), 20000); }
  catch { return "Telefón sa nespojil so službou upozornení. Skúste to, prosím, neskôr."; }
  const o = await vybav("/app/upozornenia", {akcia: "zapni", endpoint: odber.endpoint});
  if (!o.ok) { await odber.unsubscribe(); return o.sprava; }
  // Kto mal upozornenia zapnuté na portáli v tom istom telefóne, dostával by každé dvakrát.
  prepnuti++;
  return "";
}

// Kto si ich zapol na portáli v tom istom telefóne, má ich zapnuté aj tu. Vypnutie preto zruší oba odbery, inak by správy chodili ďalej.
const ODBERY = ["/app/"];
/* Či na tento telefón chodia upozornenia: true, false, alebo null, keď sa to nedá zistiť. Výsledok sa nikde neodkladá, každý sa pýta sám.
   Keď sa počas zisťovania v aplikácii prepínalo, výsledok už nemusí byť pravda, preto je tiež null. */
let prepnuti = 0;
async function chodia() {
  const pred = prepnuti, vysledok = await (async () => {
    if (Notification.permission !== "granted") return false;
    let vie = true;
    for (const rozsah of ODBERY) {
      let odber;
      try { odber = await odberz(rozsah); } catch { vie = false; continue; }
      if (!odber) continue;
      const o = await vybav("/app/upozornenia", {akcia: "stav", endpoint: odber.endpoint});
      if (o.zapnute) return true;
      vie = vie && o.ok;
    }
    return vie ? false : null;
  })().catch(() => null);
  return pred === prepnuti ? vysledok : null;
}

/* Kto ponuku odložil alebo si upozornenia sám vypol, toho sa týždeň nepýtame. */
const NESKOR = "app-upozornenia-nie", POKOJ = 7 * 864e5;
let nie = 0;
try { nie = +localStorage.getItem(NESKOR) || 0; } catch { /* bez úložiska sa ponúknu aj nabudúce */ }
function odloz() {
  nie = Date.now() + POKOJ;
  try { localStorage.setItem(NESKOR, nie); } catch { /* platí do zatvorenia */ }
}

zariadenie.ponuka = () => {
  let chodi = null, videne = 0, zistuje = false, dalsie = 0, miesto = true;  // `chodi` je len z posledného vlastného overenia tejto karty
  const zapinac = h("button.tl.hlavne", {type: "button", onclick: async () => {
    zapinac.disabled = true;
    let chyba;
    try { chyba = await zapni(); } catch { chyba = "Nepodarilo sa. Skúste to, prosím, znova."; }
    zapinac.disabled = false;
    povedz(chyba || "Upozornenia sú zapnuté.", !!chyba);
    obnov(miesto);
  }}, "Zapnúť");
  const popis = h("span"), el = h("section.m-ponuka", {hidden: true, "aria-label": "Upozornenia"},
    h("p", {}, h("strong", {}, "Zapnite si upozornenia na tomto telefóne"), popis),
    h("div.rad", {}, zapinac, h("button.tl", {type: "button", onclick: () => {
      odloz();
      obnov(miesto);
    }}, "Teraz nie")));
  /* `volne` = na úvode práve nie je iná ponuka, dve naraz by človeka zahltili. */
  function obnov(volne) {
    miesto = volne;
    // V aplikácii pre Android upozornenia prehliadača nechodia, správy z domu v nej nosí jej vlastné spojenie.
    const mozno = VIE && !globalThis.Obal && pozadie.osobneSpravy() && (!APPLE || naPloche());
    if (mozno) text(popis, pozadie.popisSprav("Povieme vám o úniku vody, o poplachu a o tom, čo od vás dom potrebuje potvrdiť."));
    if (videne !== prepnuti) [videne, chodi, dalsie] = [prepnuti, null, 0];
    // Zapnúť sa dajú aj na portáli v tom istom telefóne. Kým nechodia, overuje sa to preto znova, najviac raz za minútu.
    if (mozno && chodi !== true && !zistuje && dom.ide && Date.now() >= Math.max(nie, dalsie)) {
      zistuje = true;
      chodia().then(v => { [chodi, zistuje, dalsie] = [v, false, Date.now() + 60000]; obnov(miesto); });
    }
    skry(el, !volne || !mozno || chodi !== false || Date.now() < nie);
  }
  return {el, obnov};
};

async function vypni() {
  let vie = true;
  odloz();
  for (const rozsah of ODBERY) {
    const odber = await odberz(rozsah);
    if (!odber) continue;
    await odber.unsubscribe();
    vie = (await vybav("/app/upozornenia", {akcia: "vypni", endpoint: odber.endpoint})).ok && vie;
  }
  prepnuti++;
  return vie ? "" : "V tomto telefóne sú vypnuté, dom sa o tom dozvie neskôr.";
}

/* Po odhlásení na toto zariadenie už nič nepríde a nič na ňom neostane. Zlyhanie jedného kroku druhý nezastaví a odhlásenie nečaká dlhšie ako dve sekundy. */
zariadenie.utichni = () => {
  if (!navigator.serviceWorker) return Promise.race([new Promise(r => setTimeout(r, 2000)), pozadie.skonci()]);
  const vsade = f => navigator.serviceWorker.getRegistrations().then(r => Promise.allSettled(r.filter(x => new URL(x.scope).pathname === "/app/").map(f)));
  return Promise.race([new Promise(r => setTimeout(r, 2000)), Promise.allSettled([pozadie.skonci(), vsade(async r => (await r.getNotifications()).forEach(n => n.close())),
    vsade(async r => (await r.pushManager?.getSubscription())?.unsubscribe())])]);
};

// Tablet v obale: čo sa nastavuje raz pri zavesení. Vidí to správca, na spoločnom tablete ten, kto ho odomkol PIN-om, a kým nie je všetko nastavené, každý, kto ho práve vešia.
let obnovObal = null;  // naraz je otvorený najviac jeden panel, stačí jeden poslucháč na celý čas
addEventListener("app-obal", () => obnovObal?.());
const OBAL = globalThis.Obal, stavObalu = () => { try { return JSON.parse(OBAL.stav()); } catch { return null; } };
/* Telefón každých päť minút, spoločný tablet každých 30 sekúnd povie, aké vydanie obalu tu beží. Portál odpovie, či si toto zariadenie smie vziať nové: najprv ho dostane jedno, ostatné až po ňom.
   Vymení sa len v pokoji a portál sa tesne pred tým opýta ešte raz. */
let hlasene = 0, smie = 0;
export async function hlasObal(pokoj, zobudenie) {
  const s = OBAL && dom.ide && stavObalu();
  const tablet = dom.popis?.spolocny?.tablet && !s?.telefon;
  if (!s?.id || Date.now() - hlasene < (pokoj && smie > s.cislo ? 0 : tablet ? 30000 : 300000)) return;
  hlasene = Date.now();
  const b = s.bateria || {}, vymen = pokoj && smie > s.cislo;
  smie = 0;
  // Bez ovládania domácnosti sa telefón nepodieľa na overení vydania pre ostatných.
  const p = dom.popis;
  const osobne = !p.spolocny?.tablet && (p.domacnost?.hlavna === false || p.relacia.prava?.includes("ovladat") === false);
  if (osobne && (!Number.isInteger(p.novaapp?.cislo) || p.novaapp.cislo <= s.cislo || s.aktualizacie !== "samy")) return;
  const o = osobne ? await vybav("/app/instalacia", {over_vydanie: s.id, cislo: s.cislo})
    : await vybav("/app/zariadenie", {id: s.id, cislo: s.cislo, samy: s.aktualizacie === "samy" ? "1" : "", android: s.android || "", vysledok: s.vysledok || "",
    percent: b.percent ?? "", nabija: b.nabija ? "1" : "", teplota: b.teplota == null ? "" : Math.round(b.teplota)});
  if (tablet && p === dom.popis && p.spolocny.zobudenie === true && o.ok && typeof o.zobudenie === "boolean" && Number.isSafeInteger(o.zmena) && o.zmena >= 0) zobudenie?.(o.zobudenie, o.zmena);
  smie = o.ok ? o.obal : 0;
  if (vymen && smie > s.cislo) {
    smie = 0;
    // Starý telefón by sa tu sám reštartoval v popredí. Má aj pravidelnú údržbu.
    if (!s.telefon || s.cislo >= 5) OBAL.aktualizuj?.();
  }
}
function tablet() {
  const s = OBAL && stavObalu();
  if (!s || !zariadenie.prve() && !dom.popis.relacia.spravca && !dom.popis.spolocny?.s_pin?.length) return null;
  const deti = [];
  if ((!s.telefon || dom.popis.spolocny?.tablet) && (!OBAL.spravca || !dom.popis.spolocny?.s_pin?.length)) return null;
  const odkaz = (nazov, popis, co) => h("button.scena", {type: "button", onclick: () => {
    if (s.telefon && !dom.popis.spolocny?.tablet) return OBAL.nastavenia?.(co);
    if (!dom.ide || !OBAL.spravca || !dom.popis.spolocny?.s_pin?.length) return povedz("Potrebujete spojenie s domom, aktuálnu aplikáciu a PIN správcu.", true);
    otvor("pin", co);
  }}, ikona("nastavenia"), h("span", {}, nazov, h("small", {}, popis)));
  if (!s.domovska) deti.push(odkaz("Spúšťať po zapnutí tabletu", "Vyberte Redimo Domov ako domovskú aplikáciu.", "domov"));
  if (s.aktualizacie === "povolit") deti.push(odkaz("Povoliť aktualizácie", "Povoľte aktualizácie na pozadí. Android môže požiadať o potvrdenie.", "aktualizacie"));
  deti.push(odkaz("Nastavenia Androidu", "Wi-Fi, zvuk a aktualizácie tabletu.", "android"));
  if (s.cislo) deti.push(h("p.poznamka", {}, "Vydanie aplikácie " + s.cislo + ". " + ({samy: "Aktualizuje sa samo.", povolit: "Aktualizácie čakajú na povolenie.",
    pripravit: "Samo sa aktualizuje len tablet pripravený podľa návodu na portáli v časti Aplikácia."}[s.aktualizacie] || "")));
  return h("div.mriezka", {}, deti);
}

zariadenie.prve = () => { const s = OBAL && stavObalu(); return OBAL ? !s?.domovska || s.aktualizacie === "povolit" : !naPloche(); };
zariadenie.cast = () => {
  if (document.documentElement.dataset.forma !== "telefon") return tablet();
  const deti = [], beh = pozadie.dlazdica(), stav = OBAL && stavObalu();
  if (stav?.telefon && Number.isSafeInteger(stav.cislo) && stav.cislo > 0 && stav.cislo < 2147483647) {
    deti.push(h("p.poznamka", {}, "Vydanie aplikácie " + stav.cislo));
  }
  if (beh) { deti.push(beh); obnovObal = beh.obnov; }
  if (INSTALACIA?.mozna()) deti.push(h("button.scena", {type: "button", onclick: () => { zavri(); INSTALACIA.ukaz(); }}, ikona("plus"), h("span", {}, "Pridať na plochu", h("small", {}, "Pridá ikonu webovej verzie."))));
  if (APPLE && !naPloche() && pozadie.osobneSpravy()) return h("div.mriezka", {}, deti, h("p.poznamka", {}, "Upozornenia sa dajú zapnúť, keď je aplikácia na ploche."));
  if (OBAL || !VIE || !pozadie.osobneSpravy()) return deti.length ? h("div.mriezka", {}, deti) : null;

  let zapnute = false, ide = true;
  const napis = h("span.d-stav", {}, "zisťujem"), skuska = h("button.tl.male", {type: "button", hidden: true, onclick: async () => {
    skuska.disabled = true;
    const o = await vybav("/app/upozornenia", {akcia: "skus"});
    povedz(o.ok ? "Skúšobné upozornenie je na ceste." : o.sprava, !o.ok);
    skuska.disabled = false;
  }}, "Vyskúšať");
  const tl = h("button.d-hlavne", {type: "button", role: "switch", "aria-checked": "false", onclick: async () => {
    if (ide) return;
    ide = true;
    text(napis, zapnute ? "vypínam" : "zapínam");
    let chyba;
    try { chyba = await (zapnute ? vypni() : zapni()); } catch { chyba = "Nepodarilo sa. Skúste to, prosím, znova."; }
    if (chyba) povedz(chyba, true);
    await zisti();
  }}, ikona("zvoncek"), h("span.d-text", {}, h("span.d-nazov", {}, "Upozornenia"), napis, h("span.d-popis", {}, pozadie.popisSprav("Únik vody, poplach a správy z domu, aj keď je telefón zamknutý."))));
  const el = h("div.dlazdica", {}, tl);
  async function zisti() {
    zapnute = !!await chodia();
    ide = false;
    aria(tl, "checked", zapnute);
    if (zapnute) el.dataset.zap = ""; else delete el.dataset.zap;
    text(napis, zapnute ? "zapnuté" : "vypnuté");
    skry(skuska, !zapnute);
  }
  zisti();
  return h("div.pod-sebou", {}, ...deti, el, h("div.rad", {}, skuska));
};
