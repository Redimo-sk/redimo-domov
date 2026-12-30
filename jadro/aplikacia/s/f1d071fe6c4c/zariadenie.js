// Toto zariadenie: pridanie k domácnosti, aplikácia na ploche a upozornenia. Posledné dve patria telefónu, stena všetko povie sama na obrazovke.
import {h, ikona, text, aria, skry} from "./zaklad.js";
import {dom, vybav, zacni, zastav, zabudni, naOdhlasene} from "./spojenie.js";
import {vezmiPozvanku, pridaj as pridajKluc, prihlas} from "./kluc.js";
import {zariadenie, povedz, volba, zavri} from "./panely.js";

const INSTALACIA = globalThis.RedimoInstalacia;  // instaluj.js: karta s ponukou sa ukáže sama, tu sa k nej dá kedykoľvek vrátiť

export function forma() {
  let volba = "auto";
  try { volba = localStorage.getItem("app-forma") || "auto"; } catch { /* bez úložiska rozhodne veľkosť */ }
  const adresa = new URLSearchParams(location.search).get("forma");
  if (["stena", "telefon"].includes(adresa)) return adresa;
  return volba !== "auto" ? volba : Math.min(innerWidth, innerHeight) >= 560 ? "stena" : "telefon";
}

const naPloche = () => matchMedia("(display-mode: standalone), (display-mode: fullscreen)").matches || navigator.standalone === true;
// Aplikácia má na ploche vlastnú ikonu, alebo beží v okne portálu, ktorý tam už bol. Vtedy sa má z jeho ikony otvárať rovno ona.
let vOknePortalu = false;
try {
  if (new URLSearchParams(location.search).get("z") === "plocha") sessionStorage.setItem("app-vlastna", "1");
  vOknePortalu = matchMedia("(display-mode: standalone)").matches && !sessionStorage.getItem("app-vlastna") && !globalThis.Obal;
  if (vOknePortalu && localStorage.getItem("app-prva") === null) localStorage.setItem("app-prva", "1");
} catch { /* bez úložiska ostane všetko pri starom */ }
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
  const portal = await odberz("/");
  if (portal) { await vybav("/app/upozornenia", {akcia: "vypni", endpoint: portal.endpoint}); await portal.unsubscribe(); }
  return "";
}

// Kto si ich zapol na portáli v tom istom telefóne, má ich zapnuté aj tu. Vypnutie preto zruší oba odbery, inak by správy chodili ďalej.
const ODBERY = ["/app/", "/"];
async function vypni() {
  let vie = true;
  for (const rozsah of ODBERY) {
    const odber = await odberz(rozsah);
    if (!odber) continue;
    await odber.unsubscribe();
    vie = (await vybav("/app/upozornenia", {akcia: "vypni", endpoint: odber.endpoint})).ok && vie;
  }
  return vie ? "" : "V tomto telefóne sú vypnuté, dom sa o tom dozvie neskôr.";
}

/* Po odhlásení na toto zariadenie už nič nepríde a nič na ňom neostane. Zlyhanie jedného kroku druhý nezastaví a odhlásenie nečaká dlhšie ako dve sekundy. */
zariadenie.utichni = () => {
  if (!navigator.serviceWorker) return Promise.resolve();
  const vsade = f => navigator.serviceWorker.getRegistrations().then(r => Promise.allSettled(r.map(f)));
  return Promise.race([new Promise(r => setTimeout(r, 2000)), Promise.allSettled([vsade(async r => (await r.getNotifications()).forEach(n => n.close())),
    vsade(async r => (await r.pushManager?.getSubscription())?.unsubscribe())])]);
};

// Tablet v obale: čo sa nastavuje raz pri zavesení. Vidí to správca, na spoločnom tablete ten, kto ho odomkol PIN-om, a kým nie je všetko nastavené, každý, kto ho práve vešia.
let obnovObal = null;  // naraz je otvorený najviac jeden panel, stačí jeden poslucháč na celý čas
addEventListener("app-obal", () => obnovObal?.());
const OBAL = globalThis.Obal, stavObalu = () => { try { return JSON.parse(OBAL.stav()); } catch { return null; } };
/* Každých päť minút povie, aké vydanie obalu tu beží. Portál odpovie, či si toto zariadenie smie vziať nové: najprv ho dostane jedno, ostatné až po ňom.
   Vymení sa len v pokoji a portál sa tesne pred tým opýta ešte raz. */
let hlasene = 0, smie = 0;
export async function hlasObal(pokoj) {
  const s = OBAL && dom.ide && stavObalu();
  if (!s?.id || Date.now() - hlasene < (pokoj && smie > s.cislo ? 0 : 300000)) return;
  hlasene = Date.now();
  const b = s.bateria || {}, vymen = pokoj && smie > s.cislo;
  smie = 0;
  const o = await vybav("/app/zariadenie", {id: s.id, cislo: s.cislo, samy: s.aktualizacie === "samy" ? "1" : "", android: s.android || "", vysledok: s.vysledok || "",
    percent: b.percent ?? "", nabija: b.nabija ? "1" : "", teplota: b.teplota == null ? "" : Math.round(b.teplota)});
  smie = o.ok ? o.obal : 0;
  if (vymen && smie > s.cislo) { smie = 0; OBAL.aktualizuj(); }
}
function tablet() {
  const s = OBAL && stavObalu();
  if (!s || !zariadenie.prve() && !dom.popis.relacia.spravca && !dom.popis.spolocny?.povysenie) return null;
  const deti = [];
  if (s.kamera) {
    const napis = h("span.d-stav"), tl = h("button.d-hlavne", {type: "button", role: "switch", onclick: () => OBAL.pohyb(tl.getAttribute("aria-checked") !== "true")}, ikona("pohyb"),
      h("span.d-text", {}, h("span.d-nazov", {}, "Rozsvietiť pri priblížení"), napis, h("span.d-popis", {}, "Predná kamera len zistí pohyb. Obraz sa neukladá a nikam neodíde."))), el = h("div.dlazdica", {}, tl);
    const obnov = () => { const {pohyb} = stavObalu() || {}; aria(tl, "checked", pohyb); text(napis, pohyb ? "zapnuté" : "vypnuté"); if (pohyb) el.dataset.zap = ""; else delete el.dataset.zap; };
    obnovObal = obnov;
    obnov();
    deti.push(el);
  }
  const odkaz = (nazov, popis, akcia) => h("button.scena", {type: "button", onclick: akcia}, ikona("nastavenia"), h("span", {}, nazov, h("small", {}, popis)));
  if (!s.domovska) deti.push(odkaz("Spúšťať po zapnutí tabletu", "Vyberte Redimo Domov ako domovskú aplikáciu.", () => OBAL.nastavenia("domov")));
  if (s.aktualizacie === "povolit") deti.push(odkaz("Povoliť aktualizácie", "Stačí raz. Nové verzie sa potom nainštalujú samy.", () => OBAL.nastavenia("aktualizacie")));
  deti.push(odkaz("Nastavenia Androidu", "Wi-Fi, zvuk a aktualizácie tabletu.", () => OBAL.nastavenia("android")));
  if (s.cislo) deti.push(h("p.poznamka", {}, "Vydanie aplikácie " + s.cislo + ". " + ({samy: "Aktualizuje sa samo.", povolit: "Aktualizácie čakajú na povolenie.",
    pripravit: "Samo sa aktualizuje len tablet pripravený podľa návodu na portáli v časti Aplikácia."}[s.aktualizacie] || "")));
  return h("div.mriezka", {}, deti);
}

zariadenie.prve = () => { const s = OBAL && stavObalu(); return OBAL ? !s?.domovska || s.aktualizacie === "povolit" : !naPloche(); };
zariadenie.cast = () => {
  if (document.documentElement.dataset.forma !== "telefon") return tablet();
  const deti = [];
  if (INSTALACIA?.mozna()) deti.push(h("button.scena", {type: "button", onclick: () => { zavri(); INSTALACIA.ukaz(); }}, ikona("plus"), h("span", {}, "Pridať na plochu", h("small", {}, "Otvorí sa ako každá iná aplikácia."))));
  if (vOknePortalu) deti.push(h("div", {}, h("p.poznamka", {}, "Ikona na ploche otvára"), volba("Ikona na ploche otvára", [{id: "1", nazov: "Túto aplikáciu"}, {id: "0", nazov: "Portál"}],
    () => { try { return localStorage.getItem("app-prva") || "0"; } catch { return "0"; } }, id => { try { localStorage.setItem("app-prva", id); } catch { /* nezapamätá sa */ } })));
  if (APPLE && !naPloche()) return h("div.mriezka", {}, deti, h("p.poznamka", {}, "Upozornenia sa dajú zapnúť, keď je aplikácia na ploche."));
  if (!VIE || !dom.popis.upozornenia) return deti.length ? h("div.mriezka", {}, deti) : null;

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
  }}, ikona("zvoncek"), h("span.d-text", {}, h("span.d-nazov", {}, "Upozornenia"), napis, h("span.d-popis", {}, "Únik vody, poplach a správy z domu, aj keď je telefón zamknutý.")));
  const el = h("div.dlazdica", {}, tl);
  async function zisti() {
    zapnute = false;
    for (const rozsah of ODBERY) {
      let odber = null;
      try { odber = await odberz(rozsah); } catch { /* prehliadač odber nedá, ostane vypnuté */ }
      if (odber && !zapnute) zapnute = Notification.permission === "granted" && !!(await vybav("/app/upozornenia", {akcia: "stav", endpoint: odber.endpoint})).zapnute;
    }
    ide = false;
    aria(tl, "checked", zapnute);
    if (zapnute) el.dataset.zap = ""; else delete el.dataset.zap;
    text(napis, zapnute ? "zapnuté" : "vypnuté");
    skry(skuska, !zapnute);
  }
  zisti();
  return h("div.pod-sebou", {}, ...deti, el, h("div.rad", {}, skuska));
};

// ------------------------------------------------------------ server, ktorý prihlasuje kľúčom
function cela(...deti) {
  document.querySelectorAll("dialog[open]").forEach(d => d.close());
  document.documentElement.dataset.forma = forma();
  document.getElementById("app").replaceChildren(...deti);
}
naOdhlasene.f = () => cela(h("main.pridanie", {}, h("h1", {}, "Toto zariadenie je odhlásené."), h("p", {}, "Požiadajte správcu domácnosti o novú pozvánku."),
  OBAL && stavObalu()?.kamera && h("div.rad", {}, h("button.tl.hlavne", {type: "button", onclick: () => OBAL.skenuj()}, "Prečítať kód"))));

/* Pozvánka z adresy. True, keď sa aplikácia najprv pýta človeka a dom sa zatiaľ nenačíta. */
export function pozvanka() {
  const p = vezmiPozvanku();
  if (p === null) return false;
  if (!p) { povedz("Táto pozvánka nie je úplná. Požiadajte, prosím, správcu domácnosti o novú.", true); return false; }
  zastav();
  const meno = forma() === "stena" ? "Tablet" : "Telefón", chyba = h("p.r-chyba", {role: "alert"});
  const pole = h("input.n-pole", {type: "text", value: meno, maxlength: 60, autocomplete: "off", enterkeyhint: "done"}), pridat = h("button.tl.hlavne", {}, "Pridať");
  const nie = h("button.tl", {type: "button", onclick: () => dalej()}, "Teraz nie"), dalej = () => { cela(h("p.otvaram", {role: "status"}, "Otváram domov…")); zacni(); };
  cela(h("main.pridanie", {}, h("h1", {}, "Pridať toto zariadenie k domácnosti?"), h("form", {onsubmit: async u => {
    u.preventDefault();
    if (pridat.disabled) return;
    pridat.disabled = nie.disabled = true;
    text(chyba, "");
    const o = await pridajKluc(p, pole.value.trim() || meno);
    if (o.ok) {
      zabudni();  // posledný stav mohol patriť inému človeku alebo domu
      await prihlas().catch(() => { /* bez siete sa prihlási pri prvom spojení */ });
      return dalej();
    }
    text(chyba, o.sprava);
    pridat.disabled = nie.disabled = false;
  }}, h("label", {}, "Ako sa má volať", pole), chyba, h("div.rad", {}, pridat, nie))));
  return true;
}
