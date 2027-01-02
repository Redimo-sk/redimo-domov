// Kde sme: poloha ľudí, ktorí si ju navzájom ukazujú, a nastavenie vlastnej. Kto čo uvidí, rozhoduje server.
// Mapový podklad je len z domu a len keď ho dom ponúkne. Bez neho ostane zoznam ľudí s časom, nič sa nesťahuje z cudzej služby.
import {h, text, skry, zoznam, hodiny, datum, mena} from "./zaklad.js";
import {dom, vybav, teraz} from "./spojenie.js";
import {OBSAH, otvor, jeOtvoreny, povedz, spytajSa, tlacidlo} from "./panely.js";
import {zapni as zapniPozadie} from "./behnapozadi.js";
import {mapaOsob} from "./mapa.js";

const OBNOV_MS = 15000, OBAL = globalThis.Obal;
// Beh na pozadí zapnutý pre polohu príchod a odchod nezapne, ten má vlastný súhlas v časti Dom.
const BEH = "Zdieľanie polohy potrebuje beh aplikácie na pozadí. Zapnúť ho? Príchody a odchody sa tým nezapnú.";
const stavObalu = () => { try { return JSON.parse(OBAL.stav()); } catch { return {}; } };
const vieMerat = () => !!(dom.popis?.pozadie && OBAL?.pozadie && OBAL.poloha && stavObalu().telefon);  // polohu posiela len aplikácia pre Android, staršie vydanie to ešte nevie
const DOBY = [["0", "Len posledná poloha"], ["30", "30 dní"]];  // dlhšie dom polohu neuchová
const doba = n => n == null ? "stale" : String(n);
const dobou = n => n == null ? "bez obmedzenia" : n === 0 ? "len posledná poloha" : n === 365 ? "jeden rok" : n === 1 ? "jeden deň" : n < 5 ? n + " dni" : n + " dní";
/* Mená všetkých, ktorým sa poloha ukazuje. Staršie vydania ich potrebujú aj pre oznámenie. */
const komu = ja => menami([...ja.stali, ...ja.divaci.filter(d => !ja.stali.some(s => s.osoba === d.osoba))]) || mena(ja.citaju);
const menami = ludia => mena(ludia.map(o => o.meno));

/* „o 14:20“, včera s dňom a staršie s dátumom. Bez dňa by včerajšia poloha vyzerala ako dnešná. */
const cas = kedy => {
  const d = new Date(kedy), den = datum(d), ted = teraz();
  return den === datum(ted) ? hodiny(d) : den === datum(new Date(+ted - 864e5)) ? "včera " + hodiny(d) : d.getDate() + ". " + (d.getMonth() + 1) + ". " + hodiny(d);
};
export function veta(o) {
  if (o.stav === "vypnute") return "Zdieľanie polohy má vypnuté.";
  if (o.stav === "caka") return "Čakáme na prvú polohu.";
  if (o.stav === "mlci") return (o.adresa ? o.adresa + ", naposledy " : "Poloha naposledy ") + cas(o.naposledy) + ". Telefón sa teraz neozýva.";
  return (o.adresa ? o.adresa + ", od " : "Na rovnakom mieste od ") + cas(o.od) + (o.presnost > 200 ? " (približne)" : "");
}

const ukazuju = o => o.ludia.filter(x => x.stav !== "vypnute");
const posledne = x => x.naposledy ? (x.adresa || "Na mape") + " · naposledy " + cas(x.naposledy) : veta(x);

async function uloz(polia) {
  let o = await vybav("/app/poloha", polia);
  if (o.otazka) {
    if (!await spytajSa(o.otazka)) return null;
    o = await vybav("/app/poloha", {...polia, potvrdene: "ano"});
  }
  povedz(o.ok && polia.akcia === "potvrd" ? "Nastavenia zdieľania sú uložené." : o.sprava, !o.ok);
  return o.ok ? o : null;
}

/* Obrazovka súhlasu. Povie, čo sa posiela, ako často, komu a ako to vypnúť. Nič neplatí, kým človek neťukne na tlačidlo. */
function suhlas(o, verzia, dieta, hotovo) {
  const divaci = o.mozni.filter(m => !o.stali.some(s => s.osoba === m.osoba)).map(m => ({...m, pole: h("input", {type: "checkbox", checked: o.divaci.some(d => d.osoba === m.osoba)})}));
  const zvolena = o.zapnute ? doba(o.uchovat) : "0", moznosti = DOBY.some(d => d[0] === zvolena) ? DOBY : [...DOBY.slice(0, 1), [zvolena, dobou(o.uchovat)], ...DOBY.slice(1)];
  const dlzka = h("select", {id: "ks-doba"}, moznosti.map(([k, n]) => h("option", {value: k, selected: k === zvolena}, n)));
  const tl = h("button.tl.hlavne", {type: "submit"}, dieta ? "Zapnúť" : "Zdieľať polohu");
  if (!o.stali.length && !divaci.length) tl.disabled = true;
  return h("form.ks-suhlas", {onsubmit: async u => {
    u.preventDefault();
    const vybrani = divaci.filter(d => d.pole.checked).map(d => d.osoba);
    if (!vybrani.length && !o.stali.length) return povedz("Vyberte, prosím, aspoň jedného človeka.", true);
    tl.disabled = true;
    if (!dieta && !o.zapnute && vieMerat() && !stavObalu().pozadie &&
        !await spytajSa(BEH)) {
      tl.disabled = false;
      return;
    }
    if (!tl.isConnected) return;
    const von = await uloz({akcia: "potvrd", osoba: o.osoba, divaci: vybrani.join(","), uchovat: dlzka.value, suhlas: verzia});
    tl.disabled = false;
    if (von) hotovo(von, true);
  }}, h("h3", {}, dieta ? "Poloha – " + o.meno : "Zdieľanie mojej polohy"),
    h("p", {}, verzia),
    h("p", {}, (dieta ? "Telefón dieťaťa" : "Tento telefón") + " pošle presnú polohu každú minútu, keď je v pohybe. V pokoji pošle každých desať minút len správu, že sa nič nezmenilo."),
  h("fieldset", {}, h("legend", {}, "Kto ju uvidí"),
    o.stali.map(s => h("p.ks-volba", {}, h("strong", {}, "✓ " + s.meno), " (správca, zahrnutý automaticky)")),
    divaci.map(d => h("label.ks-volba", {}, d.pole, d.meno)),
    !divaci.length && h("p.poznamka", {}, o.stali.length
      ? "Všetci dostupní príjemcovia sú už zahrnutí. Stačí potvrdiť zdieľanie."
      : "V spoločnej domácnosti zatiaľ nemáte ďalšieho dospelého člena. Skontrolujte členstvo v časti Členovia.")),
  o.stali.length ? h("p.poznamka", {}, "Počas zdieľania patria správcovia medzi príjemcov. Zdieľanie môžete vypnúť pre všetkých.") : null,
    o.citaju.length ? h("p", {}, "Poslednú polohu, bez histórie, si môžu prečítať aj: " + mena(o.citaju) + ".") : null,
    h("label.ks-doba", {for: "ks-doba"}, "Ako dlho uchovať históriu", dlzka),
    h("p.poznamka", {}, "Poloha je uložená len na serveri, na ktorom beží Redimo Domov. " + (dieta ? "Dieťa v aplikácii vidí, že je zapnutá a kto ju vidí." : "Vypnúť ju môžete kedykoľvek tu. Platí to hneď a pre všetkých a všetky uložené polohy sa vymažú.")),
    h("div.rad", {}, tl, h("button.tl", {type: "button", onclick: () => hotovo(null)}, "Späť")));
}

let obnovMoje = null;  // naraz je otvorený najviac jeden panel
addEventListener("app-obal", () => obnovMoje?.());  // odpoveď človeka na otázku Androidu

OBSAH.kdesme = vyber => {
  const mapa = mapaOsob(naOsobu, veta), {miesto} = mapa, detail = h("section.skupina", {hidden: true});
  const ludia = h("ul.ks-ludia"), nikto = h("p.poznamka", {role: "status"}, "Načítavam…"), moje = h("section.skupina"), deti = h("section.skupina", {hidden: true});
  const den = h("input", {type: "date", id: "ks-den", max: datum(teraz()), value: datum(teraz()), onchange: () => nacitajTrasu()}), trasaMeno = h("h3"), trasaText = h("p.poznamka", {role: "status"});
  const trasa = h("section.skupina", {hidden: true}, h("div.sk-hlava", {}, trasaMeno, tlacidlo("Skryť", () => zatvorTrasu(), {trieda: ".male"})), h("label.ks-doba", {for: "ks-den"}, "Deň", den), trasaText);
  const vnutro = h("div.ks", {}, detail, mapa.prvky, trasa, nikto, ludia, moje, deti), okno = h("div.ks", {}, vnutro);
  let beh = new AbortController(), p = null, kedy = 0, ide = false, cia = null;

  async function nacitajTrasu() {
    const chcem = cia, d = den.value;
    if (!chcem || !d) return;
    text(trasaText, "Načítavam…");
    const o = await vybav("/app/poloha/trasa?osoba=" + encodeURIComponent(chcem.osoba) + "&den=" + d, null, 10000, beh.signal);
    if (chcem !== cia || d !== den.value) return;
    const body = o.body || [];
    text(trasaText, !o.ok ? "Trasa sa teraz nedá načítať." : !body.length ? "V tento deň tu žiadna poloha nie je." : "Od " + hodiny(new Date(body[0][0])) + " do " + hodiny(new Date(body[body.length - 1][0])) + (mapa.vidno ? ", na mape je čiarou." : "."));
    mapa.trasa(body);
  }
  function zatvorTrasu() {
    cia = null;
    skry(trasa, true);
    text(trasaMeno, "");
    text(trasaText, "");
    mapa.trasa([]);
  }
  function otvorTrasu(o) {
    cia = o;
    text(trasaMeno, "Trasa – " + o.meno);
    skry(trasa, false);
    (mapa.vidno ? miesto : trasa).scrollIntoView({block: "start"});
    nacitajTrasu();
  }
  function naOsobu(osoba, vybrata = true) {
    const o = [...ukazuju(p), p.ja].find(x => x.osoba === osoba);
    if (!o || o.stav === "vypnute" || o === p.ja && !o.zapnute) return;
    vyber = osoba;
    const pribliz = () => { if (o.sirka != null) mapa.na(o); };
    if (vybrata) pribliz();
    skry(detail, false);
    // Bez mapového podkladu tlačidlo mapy nemá čo ukázať, detail ostane s časom.
    const naMape = mapa.vidno && tlacidlo("Ukázať na mape", () => { pribliz(); miesto.scrollIntoView({block: "nearest"}); });
    if (naMape) naMape.disabled = o.sirka == null;
    detail.replaceChildren(h("h3", {}, o.meno), h("p", {}, veta(o),
      o.stav === "mlci" ? " Od " + cas(o.od) : o.naposledy ? ", naposledy " + cas(o.naposledy) : ""),
      h("div.rad", {}, naMape,
        (o.trasa || o === p.ja && o.zapnute && o.uchovat !== 0) && tlacidlo("Trasa", () => otvorTrasu(o))));
    if (vybrata) detail.scrollIntoView({block: "nearest"});
  }
  const nastav = (o, dieta) => { okno.replaceChildren(suhlas(o, p.suhlas, dieta, async (von, zapnute) => {
    okno.replaceChildren(vnutro);
    if (!von) return;
    ukaz(von);
    // Úprava zoznamu divákov na druhom telefóne nesmie sama zapnúť ďalší zdroj.
    if (!vnutro.isConnected || !zapnute || dieta || !vieMerat() || (o.zapnute && stavObalu().poloha !== "ide")) return;
    if (!await zapniPozadie()) return;
    if (vnutro.isConnected && p?.ja === von.ja && von.ja.zapnute) OBAL.poloha(komu(von.ja));
  })); okno.scrollIntoView({block: "start"}); };

  const vymazMoju = async () => { const o = await uloz({akcia: "vymaz"}); if (o) { zatvorTrasu(); ukaz(o); } };
  function ukazMoje() {
    const ja = p.ja, s = stavObalu(), riadky = [h("div.sk-hlava", {}, h("h3", {}, "Moja poloha"))];
    if (ja.zapnute) {
      riadky.push(h("p", {}, "Vidí ju: " + (komu(ja) || "nikto") + "."), ja.citaju.length && h("p", {}, "Poslednú polohu si môžu prečítať aj: " + mena(ja.citaju) + "."),
        h("p", {}, "História: " + dobou(ja.uchovat) + "."), ja.koniec && h("p", {}, "Zdieľanie platí do " + cas(ja.koniec) + ". Potom sa samo vypne."),
        ja.stav && ja.stav !== "vypnute" && h("p", {}, "Teraz: " + veta(ja)));
      if (vieMerat()) {
        if (s.pozadie && s.poloha === "ide" && ja.stav === "zive") riadky.push(h("p", {}, "Vaša poloha sa zdieľa."));
        const zapni = async () => {
          if (s.poloha === "vypnuta" && !await spytajSa("Ak už polohu posiela iný telefón, údaje z oboch sa môžu miešať. Chcete posielať polohu aj z tohto telefónu?")) return;
          if (p?.ja !== ja || !ja.zapnute || !vnutro.isConnected) return;
          if (!stavObalu().pozadie && !await spytajSa(BEH)) return;
          if (!await zapniPozadie()) return;
          if (p?.ja === ja && ja.zapnute && vnutro.isConnected) OBAL.poloha(komu(ja));
        };
        if (s.poloha === "vypnuta") riadky.push(h("p", {}, "Tento telefón ju teraz neposiela."), h("div.rad", {}, tlacidlo("Posielať z tohto telefónu", zapni, {trieda: ".hlavne"})));
        else if (s.poloha === "povolit") riadky.push(h("p", {}, "Android polohu tejto aplikácii nedáva. Povoľte, prosím, presnú polohu vždy a skontrolujte, či je poloha v telefóne zapnutá."), h("div.rad", {}, tlacidlo("Povoliť", zapni, {trieda: ".hlavne"}), tlacidlo("Nastavenia telefónu", () => OBAL.nastavenia?.("poloha"))));
      }
      if (!ja.smie) riadky.push(h("p.poznamka", {}, "Zapol ju správca domácnosti. Keď ju chcete vypnúť, povedzte mu."));
      else riadky.push(h("div.rad", {}, tlacidlo("Vypnúť", async () => { const o = await uloz({akcia: "vypni"}); if (o) { OBAL?.poloha?.(""); ukaz(o); } }), tlacidlo("Zmeniť príjemcov a históriu", () => nastav(ja, false)),
        ja.uchovat !== 0 && tlacidlo("Moja trasa", () => otvorTrasu(ja)), tlacidlo("Vymazať históriu", vymazMoju)));
    } else if (!ja.smie) riadky.push(h("p", {}, "Vaša poloha sa nezdieľa."));
    else if (vieMerat()) riadky.push(h("p", {}, ja.stali.length
      ? "Vaša poloha sa nezdieľa. Kto ju uvidí, vám ukážeme pred zapnutím. Správcovia domácnosti sú zahrnutí vždy."
      : "Vaša poloha sa nezdieľa. Kto ju uvidí, si vyberiete sami."), h("div.rad", {}, tlacidlo("Zdieľať polohu", () => nastav(ja, false), {trieda: ".hlavne", obrazok: "poloha"})));
    else if (!OBAL && dom.popis?.novaapp?.balik && /Android/.test(navigator.userAgent)) {
      riadky.push(h("p", {}, "Vlastnú polohu môžete zdieľať len v plnej aplikácii."),
        h("a.tl.hlavne", {href: dom.popis.novaapp.balik, download: "redimo-domov.apk"}, "Stiahnuť aplikáciu"));
    } else {
      riadky.push(h("p", {}, OBAL
        ? "Vaša poloha sa nezdieľa. Táto verzia ešte nevie odosielať polohu. Potrebujete novšiu aplikáciu pre Android."
        : "Vo webovej verzii vidíte polohu ostatných. Vlastnú polohu zapnete v aplikácii Redimo Domov pre Android."));
      const volitelni = ja.mozni.filter(m => !ja.stali.some(s => s.osoba === m.osoba));
      if (ja.stali.length) riadky.push(h("p", {}, "Po zapnutí budú automaticky zahrnutí správcovia domácnosti – " + menami(ja.stali) + "."));
      if (volitelni.length) riadky.push(h("p", {}, "V aplikácii budete môcť vybrať aj " + menami(volitelni) + "."));
      if (!OBAL) riadky.push(h("p.poznamka", {}, "Ak už máte aplikáciu pre Android, otvorte ju priamo z telefónu."));
    }
    // Vypnutím zdieľania história nezmizne. Človek ju musí vidieť a vedieť vymazať aj potom.
    if (!ja.zapnute && ja.historia) riadky.push(h("p", {}, "Uložená história ostala, vidíte ju len vy."), h("div.rad", {}, tlacidlo("Moja trasa", () => otvorTrasu(ja)), ja.smie && tlacidlo("Vymazať históriu", vymazMoju)));
    if (s.telefon && s.pozadie && s.kanalPozadia) riadky.push(
      h("p.poznamka", {}, "Vypnite iba oznámenia kanála „Beh na pozadí“, aby aplikácia bežala ďalej a správy o úniku vody a poplachu vám naďalej chodili."),
      h("div.rad", {}, tlacidlo("Skryť stále oznámenie", () => OBAL.nastavenia?.("kanalPozadia"))));
    moje.replaceChildren(...riadky.filter(Boolean));
    skry(deti, !p.deti.length);
    deti.replaceChildren(h("h3", {}, "Deti"), ...p.deti.map(o => h("div.ks-dieta", {}, h("p", {}, h("strong", {}, o.meno), o.zapnute ? "vidí ju: " + (menami([...o.stali, ...o.divaci]) || "nikto") + ", história: " + dobou(o.uchovat) : "nezdieľa sa"),
      h("div.rad", {}, tlacidlo(o.zapnute ? "Zmeniť" : "Zapnúť", () => nastav(o, true), {trieda: ".male", popis: (o.zapnute ? "Zmeniť" : "Zapnúť") + " – " + o.meno}),
        o.zapnute && tlacidlo("Vypnúť", async () => { const v = await uloz({akcia: "vypni", osoba: o.osoba}); if (v) ukaz(v); }, {trieda: ".male", popis: "Vypnúť – " + o.meno}),
        (o.zapnute || o.historia) && tlacidlo("Vymazať históriu", async () => { const v = await uloz({akcia: "vymaz", osoba: o.osoba}); if (v) ukaz(v); }, {trieda: ".male", popis: "Vymazať históriu – " + o.meno})))));
  }

  /* Server polohu vypol alebo ju tento človek už nesmie vidieť: z obrazovky zmizne všetko, čo na nej ostalo. */
  function zabudni() {
    p = null;
    zatvorTrasu();
    mapa.znic();
    detail.replaceChildren();
    skry(detail, true);
    zoznam(ludia, [], () => null);
    moje.replaceChildren();
    deti.replaceChildren();
    skry(deti, true);
    skry(nikto, false);
    text(nikto, "Poloha je teraz vypnutá.");
  }

  obnovMoje = () => { if (p && vnutro.isConnected) ukazMoje(); };

  function ukaz(o) {
    if (beh.signal.aborted) return;
    const prvy = !p;
    p = o;
    // Kto trasu prestal ukazovať, toho čiara a časy hneď zmiznú, aj keď sú práve otvorené.
    if (cia && !(cia.osoba === o.ja.osoba ? o.ja.historia || o.ja.zapnute && o.ja.uchovat !== 0 : o.ludia.some(x => x.osoba === cia.osoba && x.trasa))) zatvorTrasu();
    text(nikto, "Zatiaľ vám nikto svoju polohu neukazuje.");
    skry(nikto, o.ludia.length);
    zoznam(ludia, o.ludia.map(x => ({...x, veta: veta(x)})), x => h("li", {data: {stav: x.stav}}, h("button.ks-clovek", {type: "button", onclick: () => naOsobu(x.osoba)}, h("span.ks-bod", {"aria-hidden": "true", data: {stav: x.stav}}, h("span", {}, x.meno.slice(0, 1).toUpperCase())),
      h("span", {}, h("strong", {}, x.meno), h("small", {}, x.veta))), x.trasa && tlacidlo("Trasa", () => otvorTrasu(x), {trieda: ".male", popis: "Trasa – " + x.meno})));
    ukazMoje();
    mapa.ludia(o, () => { if (cia) nacitajTrasu(); });
    if (vyber) {
      detail.replaceChildren();
      skry(detail, true);
      naOsobu(vyber, prvy);
    }
  }
  async function obnov() {
    if (beh.signal.aborted || ide || document.hidden || !vnutro.isConnected || Date.now() - kedy < OBNOV_MS) return;
    ide = true;
    const {signal} = beh;
    const o = await vybav("/app/poloha", null, 10000, signal);
    if (signal.aborted) return;
    [ide, kedy] = [false, Date.now()];
    if (o.ok) { if (vnutro.isConnected) ukaz(o); }
    else if (!o.sprava || o.zapnuta === false) zabudni();
    else { zabudni(); text(nikto, o.sprava); }
  }
  function zastav() {
    beh.abort();
    if (okno.isConnected && !vnutro.isConnected) okno.replaceChildren(vnutro);
    zabudni();
    ide = false;
    kedy = 0;
  }
  function viditelnost() {
    if (document.hidden) zastav();
    else if (okno.isConnected && beh.signal.aborted) { beh = new AbortController(); obnov(); }
  }
  document.addEventListener("visibilitychange", viditelnost);
  function koniec() {
    clearInterval(tik);
    document.removeEventListener?.("visibilitychange", viditelnost);
    zastav();
    obnovMoje = null;
  }
  const tik = setInterval(() => { if (!okno.isConnected) koniec(); else obnov(); }, 1000);
  return {nadpis: "Kde sme", obrazok: "poloha", necinnost: 300000, deti: [okno], potom: obnov, koniec};
};
