// Zámok aplikácie na vlastnom telefóne. Prihlásenie ostáva, dom sa ukáže až po overení tvárou alebo odtlačkom. Rozhoduje server,
// tu je len obrazovka: čo zakryť, kedy sa opýtať a kam sa potom vrátiť. Spoločný tablet a dočasné prihlásenie zámok nemajú.
// Aplikácia pre Android kľúče prehliadača nemá. Odomyká sa vlastným kľúčom, ktorý telefón použije len po odtlačku alebo tvári, nikdy po PIN kóde.
import * as klucZariadenia from "./kluc.js";
import {h, ikona, text, skry, znak} from "./zaklad.js";
import {brana, dom, vybav, spoj, zatvor, zabudni, prihlas, potvrdenyKoniec, naParovanie} from "./spojenie.js";
import {povedz, spytajSa, tlacidlo} from "./panely.js";

const ZNACKA = "app-odomknute", DOTYK_MS = 30000, KONTROLA_MS = 5000, KLIK_MS = 3000;
const CAKAJ_MS = 60000;
const NEVYSLO = "Nepodarilo sa to alebo ste to zrušili. Skúste to, prosím, znova.", TICHO = "Dom teraz neodpovedá. Skúste to, prosím, o chvíľu.";
const html = document.documentElement;
let celeTexty = false, csrf = "", dokedy = 0, overene = false, zrusene = false, ide = false, kontrola = null, dotknute = 0, kliknute = 0, odchadza = false, zhasol = false;
let vlastneOverenie = false;  // ďalšie okno nepreberie odomknutie prvého ani pri návrate
let telefon = {};  // `telefon`: da = silný odtlačok alebo tvár tu je, kluc = odomykanie je zapnuté, tvar = naozaj ide o tvár

class Chyba extends Error {}
class Prihlasenie extends Chyba {}
const okno = {  // pamäť tohto okna, bez nej sa aplikácia pri štarte nezamyká dokola
  daj: k => { try { return sessionStorage.getItem(k); } catch { return null; } },
  uloz: (k, v) => { try { sessionStorage.setItem(k, v); return true; } catch { return false; } },
  zmaz: k => { try { sessionStorage.removeItem(k); } catch { /* nebolo čo zabudnúť */ } },
};
const noveOtvorenie = () => !okno.daj(ZNACKA) && okno.uloz(ZNACKA, "");

async function posli(adresa, polia, obnov = true) {
  const zrus = new AbortController(), stop = setTimeout(() => zrus.abort(), 10000);
  try {
    const o = await fetch(adresa, {redirect: "error", method: "POST", cache: "no-store", signal: zrus.signal, headers: {Accept: "application/json"}, body: new URLSearchParams({csrf, ...polia})});
    const stav = polia.akcia === "stav", s = await o.json().catch(() => null) || {};
    if (o.status === 423) {
      zamkni({kluc: s.kluc, heslo: s.heslo});
      throw new Chyba(s.chyba || NEVYSLO);
    }
    if (stav && (o.status === 401 || o.status === 403 && o.headers.get("X-Portal-Chyba") !== "csrf")) {  // Pri podpise môže 401 znamenať iba nepodarený odtlačok.
      if (!brana.zamknute) {
        znak(html, "data-zakryte", "");
        hlasenia("zamknute");
      }
      if (klucZariadenia.jeTu() && obnov && await klucZariadenia.prihlas()) return posli(adresa, polia, false);
      zatvor();
      brana.zavri?.();
      if (!brana.zamknute && !naParovanie.ide) document.getElementById("app").replaceChildren();
      prihlas(potvrdenyKoniec(o));
      if (naParovanie.ide || klucZariadenia.jeTu()) odkry();
      throw new Prihlasenie(s.chyba || NEVYSLO);
    }
    if (o.status !== 200 || o.redirected) throw Object.assign(new Chyba(s.chyba || TICHO), {stav: o.status, zrusene: polia.akcia === "obal_podpis" && o.status === 401 && s.zrusene === true});
    if (polia.akcia !== "vyzva" && !(s.ok === true && (
      s.zamyka === false && !s.zamknute || s.zamyka === true && (s.zamknute === true ||
      s.zamknute === false && Number.isFinite(s.ostava) && s.ostava > 0)))) throw new Chyba(TICHO);
    if (polia.akcia !== "vyzva") celeTexty = s.zamok_text === true;
    if (s.csrf) csrf = s.csrf;
    if (s.ostava != null) dokedy = Date.now() + s.ostava * 1000;
    return s;
  } finally { clearTimeout(stop); }
}
// Chýbajúci stav nie je súhlas s odkrytím.
async function zisti() {
  const s = await posli("/app/odomkni", {akcia: "stav"});
  brana.zamyka = s.zamyka === true;
  if (brana.zamyka) zabudni();
  return s;
}

// ------------------------------------------------------------ zakrytie
// Zakrytý obsah nevidno ani v prehľade spustených aplikácií, ani po tlačidle Späť. Odkryje ho až odpoveď servera.
const zakryte = () => html.hasAttribute("data-zakryte");
const odkry = () => znak(html, "data-zakryte", null);

function odisiel() {
  if (naParovanie.ide || !brana.zamyka || brana.zamknute) return;
  const prechod = odchadza || Date.now() - kliknute < KLIK_MS && !document.hidden;  // ťukol na odkaz do portálu v tom istom okne
  if (!zakryte() && !prechod) navigator.sendBeacon?.("/app/zamkni", new URLSearchParams({csrf}));
  if (prechod) odchadza = true;
  else hlasenia("zamknute");
  znak(html, "data-zakryte", "");
}
function vratilSa() {
  odchadza = false;
  if (document.hidden || naParovanie.ide) return;
  if (brana.zamknute && vlastneOverenie) return;  // ďalšie okno čaká na vedomé odomknutie
  if (brana.zamknute) return void zisti().then(s => s.zamknute ? ponukni() : odomknute(s), () => {});
  if (zakryte()) over().catch(e => {
    if (brana.zamknute || e instanceof Prihlasenie) return;
    znak(html, "data-zakryte", "ticho");
    spoj();
  });
}

/* Smie sa dom ukázať? false = človek vidí zámok a pokračuje sa až po odomknutí. Chyba = server neodpovedal, skúsi sa to znova. */
function over() {
  if (brana.zamknute) return Promise.resolve(false);
  if (overene && !zakryte()) return Promise.resolve(true);
  if (!overene) znak(html, "data-zakryte", "");
  if (!kontrola) kontrola = skontroluj().finally(() => { kontrola = null; });
  return kontrola;
}
async function skontroluj() {
  let s;
  try { s = await zisti(); } catch (chyba) {
    if (chyba instanceof Prihlasenie) return false;
    if (!brana.zamknute) znak(html, "data-zakryte", "ticho");
    const veta = document.querySelector(".otvaram");
    if (veta) text(veta, "Dom teraz neodpovedá. Skúšam to znova.");
    throw chyba;
  }
  if (brana.zamyka && !s.zamknute && (zhasol || !overene && noveOtvorenie() && s.cerstva !== true)) {
    if (!zhasol && s.ine_okno === true) {
      vlastneOverenie = true;
      zamkni(s);  // iba toto okno, bez samovoľnej ďalšej výzvy
      return false;
    }
    s = await posli("/app/zamkni", {hned: "1"});
    if (s.zamknute !== true) throw new Chyba(TICHO);
  }
  if (brana.zamyka && s.zamknute) { zamkni(s, true); return false; }
  return !brana.zamknute && prijate();
}
function prijate() {
  const prve = !overene;
  overene = true;
  zhasol = false;
  if (!document.hidden) odkry();  // kto medzitým odišiel, tomu sa odkryje až po návrate a novej otázke
  if (!brana.zamyka) return true;
  okno.uloz(ZNACKA, "1");
  if (prve) hlasenia("odomknute");
  return true;

}
// Kým bol telefón zamknutý, upozornenia povedali len druh. Celé znenie si služba na pozadí vyzdvihne teraz.
function hlasenia(stav) {
  if (stav === "zamknute" && celeTexty) return;
  navigator.serviceWorker?.getRegistrations?.().then(z => z.forEach(r => r.active?.postMessage(stav))).catch(() => { /* text ostane v portáli */ });
}

const vObale = () => ["biometria", "podpis", "zabudniKluc"].every(k => typeof globalThis.Obal?.[k] === "function");
const zistiTelefon = () => { try { telefon = JSON.parse(globalThis.Obal.biometria()) || {}; } catch { telefon = {}; } };
const cim = (tvar, odtlackom) => telefon.tvar ? tvar : odtlackom;

/* Podpis výzvy. Výsledok pošle obal udalosťou a patrí len k tej istej výzve. Odmietnutie nesie dôvod: zrusene, heslo, zmena alebo zamknute. */
class Bez extends Error { constructor(preco) { super(preco); this.preco = preco; } }
function podpisObalu(vyzva, novy) {
  return new Promise((ano, nie) => {
    const koniec = o => {
      removeEventListener("app-podpis", prijmi);
      clearTimeout(stop);
      if (o.podpis) ano(o); else nie(new Bez(o.preco));
    };
    const prijmi = u => { if (u.detail && u.detail.vyzva === vyzva) koniec(u.detail); }, stop = setTimeout(() => koniec({preco: "zrusene"}), CAKAJ_MS);
    addEventListener("app-podpis", prijmi);
    try {
      globalThis.Obal.podpis(vyzva, novy);
    } catch { koniec({preco: "zrusene"}); }
  });
}
async function vyzvi() {
  const v = await posli("/app/odomkni", {akcia: "vyzva"});
  if (!v.volby) throw new Chyba(v.chyba || TICHO);
  return v.volby;
}
const PRECO = {
  zmena: "V telefóne sa zmenili uložené odtlačky alebo jeho zámok. Požiadajte správcu o novú pozvánku.",
  zamknute: "Telefón teraz odtlačok neprijíma, pokusov bolo priveľa. Chvíľu počkajte.",
};

function osobnyTelefon() {
  try { return JSON.parse(globalThis.Obal.stav()).telefon === true; } catch { return false; }
}

brana.ucet = () => {
  const popis = dom.popis;
  if (!dom.ide || popis.spolocny?.tablet) return;
  const pin = h("div.pod-sebou", {hidden: true}), zamok = h("div.pod-sebou", {hidden: true});
  const el = h("section.skupina", {hidden: true}, h("div.sk-hlava", {}, h("h3", {}, "Účet")), pin, zamok);
  let stavPinu, poradie = 0, vycisti = () => {};
  const plati = n => n === poradie && el.isConnected && dom.popis === popis && !document.hidden && !brana.zamknute;
  function skryUdaje() {
    poradie++;
    vycisti();
  }
  function pozadie() { if (document.hidden) skryUdaje(); }
  function ukazCast(cast, ...deti) {
    cast.replaceChildren(...deti);
    cast.hidden = el.hidden = false;
  }
  function overZamok() {
    zistiTelefon();
    if (!brana.zamyka || !osobnyTelefon() || !vObale() || telefon.da !== true || telefon.kluc !== true)
      throw new Chyba("Najprv zapnite zámok aplikácie.");
  }
  function mojPin(stav) {
    stavPinu = stav;
    const chyba = h("p.r-chyba", {role: "alert"});
    const deti = [h("strong", {}, "Vlastný PIN"), h("p.poznamka", {}, "Na spoločnom tablete PIN na pár minút odomkne osobné veci a nastavenia.")];
    if (stav.nastaveny) deti.push(h("p", {}, stav.toto ? "PIN je nastavený na tomto telefóne." : "Nový PIN nahradí PIN z iného telefónu."));
    zistiTelefon();
    const pole = () => h("input.n-pole", {type: "password", inputmode: "numeric", autocomplete: "off", spellcheck: "false"});
    const prvy = pole(), druhy = pole();
    let hodnota = "";
    const zmaz = () => { prvy.value = druhy.value = ""; };
    vycisti = () => { zmaz(); hodnota = ""; };
    const nastav = tlacidlo(stav.nastaveny ? "Zmeniť PIN" : "Nastaviť PIN", () => zmen(false), {trieda: ".hlavne"});
    const zrus = tlacidlo("Zrušiť PIN", () => zmen(true));
    if (stav.mozno !== true) deti.push(h("p", {}, stav.sprava || "Teraz môžete PIN iba zrušiť."));
    else if (!osobnyTelefon()) deti.push(h("p", {}, "PIN si nastavíte v aplikácii v telefóne."));
    else if (!brana.zamyka) deti.push(h("p", {}, "Najprv zapnite zámok aplikácie."), zamok);
    else if (!vObale() || telefon.da !== true || telefon.kluc !== true)
      deti.push(h("p", {}, "Telefón teraz nevie potvrdiť zmenu PIN-u odtlačkom ani tvárou."));
    else deti.push(h("label", {}, "Nový PIN (6 až 8 číslic)", prvy), h("label", {}, "Zopakujte PIN", druhy), nastav);
    deti.push(chyba);
    if (stav.nastaveny) deti.push(zrus);
    ukazCast(pin, ...deti);

    async function zmen(rusim) {
      const n = poradie;
      if (nastav.disabled || !plati(n)) return;
      text(chyba, "");
      if (!rusim) {
        if (!/^[0-9]{6,8}$/.test(prvy.value)) return text(chyba, "Zadajte 6 až 8 číslic.");
        if (prvy.value !== druhy.value) return text(chyba, "PIN sa nezhoduje. Zadajte ho dvakrát rovnako.");
        hodnota = prvy.value;
      }
      zmaz();
      nastav.disabled = zrus.disabled = prvy.disabled = druhy.disabled = true;
      try {
        let polia = {akcia: "zrus"};
        if (rusim) {
          if (!await spytajSa("Zrušiť vlastný PIN na odomykanie spoločného tabletu?")) return;
        } else {
          overZamok();
          const zaznam = await klucZariadenia.ulozene();
          if (!plati(n)) return;
          if (!zaznam?.id) throw new Chyba("Telefón nemá kľúč zariadenia. Požiadajte správcu o pozvánku.");
          const v = await vybav("/zariadenie/vyzva", {id: zaznam.id});
          if (!plati(n)) return;
          if (!v.ok || !v.vyzva) throw new Chyba(v.chyba || v.sprava || TICHO);
          // Obal potvrdí človeka miestne. Podpis zámku neposielame, aby sme nepredĺžili odomknutie.
          await podpisObalu(v.vyzva, false);
          if (!plati(n)) return;
          overZamok();
          const podpis = await klucZariadenia.podpis("pin", v.vyzva, zaznam);
          if (!plati(n)) return;
          overZamok();
          polia = {akcia: "nastav", vyzva: v.vyzva, podpis, pin: hodnota};
        }
        if (!plati(n)) return;
        hodnota = "";
        const o = await vybav("/app/pin/moj", polia);
        if (!plati(n)) return;
        if (!o.ok) {
          const sprava = o.chyba || o.sprava || TICHO;
          throw new Chyba(polia.pin && sprava.includes(polia.pin) ? "PIN sa nepodarilo nastaviť. Skúste iný." : sprava);
        }
        povedz(rusim ? "PIN je zrušený." : "PIN je nastavený.");
        if (rusim && !stav.mozno) {
          stavPinu = null;
          pin.hidden = true;
          el.hidden = zamok.hidden;
        } else mojPin({...stav, nastaveny: !rusim, toto: !rusim});
      } catch (e) {
        if (plati(n)) text(chyba, e instanceof Chyba ? e.message : NEVYSLO);
      } finally {
        hodnota = "";
        nastav.disabled = zrus.disabled = prvy.disabled = druhy.disabled = false;
      }
    }
  }

  async function ponukniZamok() {
    if (!vObale() || !osobnyTelefon() || brana.zamyka) return;
    zistiTelefon();
    if (telefon.da !== true || telefon.kluc !== false) return;
    // Pred prvým zapnutím býva zámok len v popise relácie.
    if (!popis.zamok && (await vybav("/relacia.json"))?.zamok?.mozno !== true) return;
    if (!plati(0)) return;
    const stav = await vybav("/app/odomkni", {akcia: "stav"});
    if (!plati(0) || !stav?.ok || stav.zamyka !== false || stav.pridat !== true) return;
    const chyba = h("p.r-chyba", {role: "alert"});
    const zapni = tlacidlo(cim("Zapnúť zámok tvárou", "Zapnúť zámok odtlačkom"), async () => {
      const n = poradie;
      zistiTelefon();
      if (ide || !plati(n) || brana.zamyka || !osobnyTelefon() || !vObale() || telefon.da !== true || telefon.kluc !== false) return;
      ide = zapni.disabled = true;
      text(chyba, "");
      let vyraba = false;
      try {
        csrf = popis.relacia.csrf;
        const {challenge} = await vyzvi();
        if (!plati(n)) return;
        if (!challenge) throw new Chyba(TICHO);
        vyraba = true;
        const {vyzva, ...dokaz} = await podpisObalu(challenge, true);  // id, verejny, podpis, nazov a stary presne tak, ako ich dal obal
        if (!plati(n)) return;
        if (!dokaz.id || !dokaz.verejny || !dokaz.podpis) throw new Chyba(NEVYSLO);
        // Po odoslaní môže byť zámok zapnutý aj pri strate odpovede. Kľúč musí ostať.
        vyraba = false;
        let po;
        try {
          po = await posli("/app/odomkni", {...dokaz, akcia: "obal_pridaj"});
        } catch (e) {
          if (dom.popis !== popis || brana.zamknute) return;
          po = await posli("/app/odomkni", {akcia: "stav"});
          if (!po.zamyka) { vyraba = true; throw e; }
        }
        if (!po.zamyka) { vyraba = true; throw new Chyba(NEVYSLO); }
        if (dom.popis !== popis) return;
        brana.zamyka = true;
        zabudni();
        if (po.zamknute) return zamkni(po);
        prijate();
        if (document.hidden) odisiel();
        el.append(zamok);
        if (stavPinu && plati(n)) mojPin(stavPinu);
        ukazCast(zamok, h("p", {role: "status"}, "Zámok aplikácie je zapnutý."));
      } catch (e) {
        if (plati(n)) text(chyba, e instanceof Chyba ? e.message : PRECO[e.preco] || NEVYSLO);
      } finally {
        ide = zapni.disabled = false;
        if (vyraba) globalThis.Obal?.zabudniKluc?.();
      }
    });
    ukazCast(zamok, h("strong", {}, "Zámok aplikácie"), zapni, chyba);
  }

  function potom() {
    if (["vlastnik", "dospely"].includes(popis.relacia.uloha)) vybav("/app/pin/moj").then(s => {
      if (plati(0) && s?.ok && (s.mozno === true || s.nastaveny === true)) mojPin(s);
    });
    ponukniZamok();
    document.addEventListener("visibilitychange", pozadie);
    addEventListener("pagehide", skryUdaje);
    addEventListener("app-zhaslo", skryUdaje);
  }
  return {el, potom, koniec() {
    skryUdaje();
    document.removeEventListener("visibilitychange", pozadie);
    removeEventListener("pagehide", skryUdaje);
    removeEventListener("app-zhaslo", skryUdaje);
  }};
}

// ------------------------------------------------------------ zamknutá obrazovka
const chyba = h("p.r-chyba", {role: "alert"}), odomykac = h("span", {}, "Odomknúť tvárou alebo odtlačkom"), odtlacok = h("button.tl.hlavne", {type: "button", onclick: () => odomkni()}, ikona("zamok"), odomykac);
const nadpis = h("h1", {tabindex: "-1"}, "Aplikácia je zamknutá");
const obrazovka = h("main.zamknute", {}, h("img", {src: "/app/static/domov-192.png", alt: "", width: "96", height: "96"}), nadpis,
  h("p.poznamka", {}, "Domov sa ukáže, keď potvrdíte, že ste to vy."), odtlacok, h("p", {}, "Ak sa neviete overiť, požiadajte správcu o novú pozvánku."), chyba);
function ukaz() {
  zistiTelefon();
  text(odomykac, cim("Odomknúť tvárou", "Odomknúť odtlačkom"));
  skry(odtlacok, !vObale() || !telefon.da || !telefon.kluc);
}
/* `sam` = overenie sa smie ponúknuť bez ťuknutia. Po piatich minútach bez dotyku nie, telefón vtedy nikto nedrží. */
function zamkni(s = {}, sam = false) {
  hlasenia("zamknute");
  const nove = !brana.zamknute;
  if (nove) {
    Object.assign(brana, {zamknute: true, zamyka: true});
    overene = false;
    zatvor();
    zabudni();
    brana.zavri?.();
    for (const d of document.querySelectorAll("dialog[open]")) d.close();
    document.getElementById("app").replaceChildren(obrazovka);
    text(chyba, "");
    odkry();
    nadpis.focus({preventScroll: true});
  }
  ukaz(s);
  if (nove && s.heslo === undefined) zisti().then(ukaz, () => {});
  if (nove && sam) ponukni();
}
function odomknute() {
  if (!brana.zamknute) return;
  brana.zamknute = false;
  overene = zrusene = false;
  dotknute = Date.now();
  document.getElementById("app").replaceChildren(h("p.otvaram", {role: "status"}, "Otváram domov…"));
  if (brana.poOdomknuti) {
    const pokracuj = brana.poOdomknuti;
    brana.poOdomknuti = null;
    return pokracuj();
  }
  if (prijate()) spoj();
}

// Okno na overenie sa samo ponúkne raz. Kto ho zruší, má tlačidlo, dookola sa neotvára.
function ponukni() { if (!document.hidden && !zrusene && !ide && !odtlacok.hasAttribute("hidden")) odomkni(true); }

async function dokazObalu(volby) {
  const {id, podpis} = await podpisObalu(volby.challenge, false);
  return {akcia: "obal_podpis", id, podpis};
}

async function odomkni(sam = false) {
  if (ide) return;
  ide = true;
  text(chyba, "");
  try {
    const s = await zisti();  // medzitým mohol odomknúť inú kartu alebo sa odhlásiť
    if (!s.zamknute && !vlastneOverenie) return odomknute();
    const po = await posli("/app/odomkni", await dokazObalu(await vyzvi()));
    if (!po.ok || po.zamknute) throw new Chyba(po.chyba || NEVYSLO);
    vlastneOverenie = false;
    odomknute();
  } catch (e) {
    zrusene = true;
    if (e.preco === "zmena") ukaz({});
    else if (e.stav === 401 && vObale()) await zisti().catch(() => {});  // relácia mohla skončiť počas podpisu
    if (PRECO[e.preco]) { text(chyba, PRECO[e.preco]); return; }
    const siet = e.name === "AbortError" || e instanceof TypeError;
    if (!sam || e instanceof Chyba) text(chyba, e instanceof Chyba ? e.message : siet ? TICHO : NEVYSLO);
  } finally { ide = false; }
}

// ------------------------------------------------------------ dotyk a päť minút pokoja
async function dotyk(u) {
  if (naParovanie.ide || !u.isTrusted || !brana.zamyka || brana.zamknute || zakryte() || Date.now() - dotknute < DOTYK_MS) return;
  dotknute = Date.now();
  const s = await posli("/app/odomkni", {akcia: "dotyk"}).catch(e => { if (e.stav === 401 || e.stav === 403) zisti().catch(() => {}); return {}; });  // znak relácie sa vymenil v inom okne
  if (s.zamknute) zamkni(s);
}
async function strazPokoj() {
  if (naParovanie.ide || !brana.zamyka || brana.zamknute || zakryte() || kontrola || Date.now() < dokedy) return;
  const s = await zisti().catch(e => ({zamknute: !(e instanceof Prihlasenie)}));  // iná karta mohla odomknutie predĺžiť, bez odpovede platí, že čas uplynul
  if (s.zamknute) zamkni(s);
}

Object.assign(brana, {over, zamkni});
document.addEventListener("click", u => {
  const a = u.target.closest?.("a[href]");
  if (a && a.origin === location.origin && !a.target) kliknute = Date.now();
}, true);
for (const druh of ["pointerdown", "keydown"]) addEventListener(druh, dotyk, true);
document.addEventListener("visibilitychange", () => (document.hidden ? odisiel : vratilSa)());
addEventListener("pagehide", odisiel);
// Telefón zhasol, povie to aplikácia pre Android. Minúta na odskok vtedy neplatí, zamkne sa hneď, a keby odkaz neprešiel, tak po návrate.
addEventListener("app-zhaslo", () => {
  if (naParovanie.ide || !brana.zamyka || brana.zamknute) return;
  zhasol = true;
  navigator.sendBeacon?.("/app/zamkni", new URLSearchParams({csrf, hned: "1"}));
  znak(html, "data-zakryte", "");
  setTimeout(() => { if (!document.hidden) vratilSa(); }, 1500);  // zhasol len na okamih a stránka o tom nevie
});
addEventListener("app-obal", () => { if (brana.zamknute) ukaz({}); else zistiTelefon(); });  // návrat z nastavení telefónu, zahodený kľúč
addEventListener("pageshow", u => {
  if (!brana.zamyka || !u.persisted) return;
  if (!brana.zamknute) znak(html, "data-zakryte", "");
  vratilSa();
});
setInterval(strazPokoj, KONTROLA_MS);
zistiTelefon();
