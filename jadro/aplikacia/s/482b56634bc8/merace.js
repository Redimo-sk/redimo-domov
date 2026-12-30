// Osobný prehľad ostáva len v otvorenom paneli, mimo lokálnej kópie steny.
import {h} from "./zaklad.js";
import {dom, vybav} from "./spojenie.js";

const tlacidlo = (text, onclick) => h("button", {type: "button", onclick}, text);
const pole = (text, vstup) => h("label", {}, text, vstup);
const stav = () => h("input", {required: true, inputmode: "decimal", maxlength: 19, placeholder: "Napríklad 12,5"});
const oznacenie = () => h("input", {required: true, maxlength: 48});
const vyber = ponuka => h("select", {}, Object.entries(ponuka).map(([v, t]) => h("option", {value: v}, t)));
const skupiny = (riadky, kluc) => {
  const zoznam = new Map();
  for (const r of riadky) {
    if (!zoznam.has(r[kluc])) zoznam.set(r[kluc], []);
    zoznam.get(r[kluc]).push(r);
  }
  return [...zoznam.values()];
};
const hodnota = r => r.hodnota.replace(".", ",") + " " + r.jednotka;
const smer = {odber: "Odber", dodavka: "Dodávka"};

export function merace() {
  const box = h("div.merace"), oznam = h("p", {role: "status"}), obsah = h("div");
  box.append(oznam, obsah);
  const relacia = dom.popis.relacia.csrf;
  const platny = () => box.isConnected && dom.ide && relacia && dom.popis?.relacia.csrf === relacia &&
    !dom.popis.spolocny?.tablet && ["vlastnik", "dospely"].includes(dom.popis.relacia.uloha);
  let data, cas;

  async function nacitaj(text = "") {
    obsah.replaceChildren();
    if (!platny()) { oznam.textContent = "Otvorte merače na prihlásenom osobnom telefóne."; return; }
    oznam.textContent = text || "Načítavam merače…";
    data = await vybav("/app/merace");
    if (!platny()) { box.replaceChildren("Zmenilo sa prihlásenie. Otvorte merače znova."); return; }
    if (!data.ok) {
      oznam.textContent = [text, data.sprava || "Prehľad sa nepodarilo načítať."].filter(Boolean).join(" ");
      obsah.append(tlacidlo("Obnoviť prehľad", () => nacitaj()));
      return;
    }
    const format = new Intl.DateTimeFormat("sk-SK", {timeZone: data.pasmo, year: "numeric", month: "numeric",
      day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit"});
    cas = udaj => format.format(new Date(udaj));
    prehlad(text);
  }

  function prehlad(text = "") {
    oznam.textContent = text;
    obsah.replaceChildren();
    if (!data.riadky.length) obsah.append(h("p", {}, data.vlastnik ?
      "Pridajte prvý merač a opíšte číslo a stav priamo z neho." : "Prvý merač môže pridať vlastník domu."));
    if (data.vlastnik) obsah.append(tlacidlo("Pridať merač", () => formular("pridaj")));
    const archiv = h("details", {}, h("summary", {}, "Vymenené merače"));
    for (const riadky of skupiny(data.riadky, "merac")) {
      const m = riadky[0], skupina = h("section", {}, h("h3", {}, m.druh + " · " + m.cislo));
      const ciselniky = skupiny(riadky, "ciselnik");
      if (m.koniec) skupina.append(h("p", {}, "Vymenený " + cas(m.koniec)));
      for (const zaznamy of ciselniky) {
        const r = zaznamy[zaznamy.length - 1];
        const historia = h("details", {}, h("summary", {}, "História a opravy"));
        for (const o of [...zaznamy].reverse()) {
          historia.append(h("div.zaznam", {}, h(o.nahradeny ? "s" : "strong", {}, hodnota(o)),
            h("small", {}, cas(o.merane), o.nahradeny ? " · nahradený" : "", o.opravuje ? " · oprava " + cas(o.zapisane) : ""),
            o.opravitelny && tlacidlo("Opraviť stav", () => formular("oprav", o))));
        }
        skupina.append(h("article", {}, h("p", {}, smer[r.smer] + " · " + r.kod + " · násobiteľ " + r.nasobitel),
          h("strong", {}, hodnota(r)), h("small", {}, cas(r.merane)),
          !m.koniec && tlacidlo("Zapísať odpočet", () => formular("odpocet", r)), historia));
      }
      if (!m.koniec && data.vlastnik) skupina.append(tlacidlo("Vymeniť merač", () => formular("vymen", m, ciselniky)));
      (m.koniec ? archiv : obsah).append(skupina);
    }
    if (archiv.children.length > 1) obsah.append(archiv);
  }

  function formular(akcia, r, ciselniky) {
    oznam.textContent = "";
    const f = h("form", {autocomplete: "off"}), titul = h("h3", {tabindex: -1},
      {pridaj: "Nový merač", vymen: "Výmena merača", oprav: "Oprava odpočtu", odpocet: "Nový odpočet"}[akcia]);
    f.append(titul);
    if (r) f.append(h("p", {}, r.druh + " · " + r.cislo));
    const kedy = h("input", {type: "datetime-local", step: 1});
    const druh = vyber(Object.fromEntries(Object.entries(data.druhy).map(([d, j]) => [d, d + " (" + j + ")"])));
    const cislo = oznacenie(), suma = stav(), zaciatky = new Map(), konce = new Map();
    if (akcia === "pridaj") f.append(pole("Druh merača", druh));
    if (akcia === "vymen") {
      for (const riadky of ciselniky) {
        const koniec = stav(), z = riadky[riadky.length - 1];
        konce.set(z.ciselnik, koniec);
        f.append(pole("Konečný stav " + z.kod + " (naposledy " + hodnota(z) + ")", koniec));
      }
    }
    if (akcia === "pridaj" || akcia === "vymen") {
      const zoznam = h("div");
      let cis = 0;
      function pridaj() {
        const kod = oznacenie(), zac = stav(), smerPola = vyber(smer);
        const miesta = h("input", {type: "number", min: 0, max: 6, required: true, value: "6"});
        const nas = stav();
        nas.value = "1";
        kod.value = String(++cis);
        const blok = h("fieldset", {}, h("legend", {}, "Číselník " + cis), pole("Počiatočný stav", zac),
          h("details", {}, h("summary", {}, "Ďalšie nastavenia"), pole("Označenie číselníka", kod),
            pole("Smer", smerPola), pole("Desatinné miesta", miesta), pole("Násobiteľ", nas)));
        zaciatky.set(blok, () => ({kod: kod.value.trim(), smer: smerPola.value, miesta: Number(miesta.value),
          nasobitel: nas.value.trim(), stav: zac.value.trim()}));
        if (cis > 1) blok.append(tlacidlo("Odobrať číselník", () => { zaciatky.delete(blok); blok.remove(); dalsi.disabled = false; }));
        zoznam.append(blok);
        dalsi.disabled = zaciatky.size >= 32;
      }
      const dalsi = tlacidlo("Pridať ďalší číselník", pridaj);
      pridaj();
      f.append(pole(akcia === "vymen" ? "Číslo nového merača" : "Číslo merača", cislo), zoznam, dalsi);
    } else {
      f.append(h("p", {}, "Číselník " + r.kod + " · " + hodnota(r) + " · " + cas(r.merane)),
        pole("Stav v " + r.jednotka, suma));
    }
    if (akcia !== "oprav") f.append(pole("Čas v dome (" + data.pasmo + "). Nechajte prázdne pre aktuálny čas.", kedy));
    else f.append(h("p", {}, "Čas merania ostane rovnaký. Pôvodný stav nájdete v histórii."));
    const chyba = h("p", {role: "alert"}), uloz = h("button.uloz", {type: "submit"}, akcia === "vymen" ? "Potvrdiť výmenu" : "Uložiť");
    const spat = tlacidlo("Zrušiť", () => prehlad());
    f.append(chyba, uloz, spat);
    f.addEventListener("submit", async e => {
      e.preventDefault();
      if (uloz.disabled || !platny()) return;
      const d = {akcia, verzia: data.verzia};
      if (akcia !== "oprav") d.cas = kedy.value;
      if (akcia === "pridaj") d.druh = druh.value;
      if (akcia === "vymen") {
        d.merac = r.merac;
        d.konce = Object.fromEntries([...konce].map(([id, pole]) => [id, pole.value.trim()]));
      }
      if (zaciatky.size) {
        d.cislo = cislo.value.trim();
        d.zaciatky = [...zaciatky.values()].map(hodnoty => hodnoty());
      } else {
        d.hodnota = suma.value.trim();
        if (akcia === "oprav") d.odpocet = r.odpocet;
        else d.ciselnik = r.ciselnik;
      }
      const polia = [...f.elements].filter(p => !p.disabled);
      polia.forEach(p => { p.disabled = true; });
      chyba.textContent = "Ukladám…";
      const vysledok = await vybav("/app/merace", {zapis: JSON.stringify(d)});
      if (!platny()) { box.replaceChildren("Otvorte prehľad znova a overte posledný stav."); return; }
      if (vysledok.ok) return nacitaj(vysledok.zmena ? "Uložené." : "Rovnaký stav už je zaznamenaný.");
      if (vysledok.opravitelne === true) {
        polia.forEach(p => { p.disabled = false; });
        chyba.textContent = vysledok.sprava;
        return;
      }
      obsah.replaceChildren(tlacidlo("Obnoviť prehľad", () => nacitaj()));
      oznam.textContent = (vysledok.sprava || "Výsledok zápisu nie je známy.") + " Pred ďalším zápisom skontrolujte prehľad.";
    });
    obsah.replaceChildren(f);
    titul.focus();
  }
  return {nadpis: "Merače", obrazok: "kvapka", deti: [box], potom: () => nacitaj()};
}
