// Kľúč zariadenia. Server inej domácnosti nemá prihlasovacie stránky: zariadenie sa pridá pozvánkou a potom sa prihlasuje podpisom.
// Súkromný kľúč sa z prehliadača nedá vybrať. Ani on, ani podpis sa nikam nevypisujú.
let zamkni;
export function priZamknuti(f) { zamkni = f; }

const DB = "redimo-domov", SKLAD = "kluc", MOJ = "zariadenie", NOVY = "nove", ZNACKA = "app-kluc", LIMIT = 10000;
const EC = {name: "ECDSA", namedCurve: "P-256"}, PODPIS = {name: "ECDSA", hash: "SHA-256"};
const TVAR = {v: /^1$/, dom: /^d_[a-z2-7]{20}$/, odtlacok: /^[A-Za-z0-9_-]{43}$/, kod: /^[A-Za-z0-9_-]{32}$/};

// Že server prihlasuje kľúčom, hovorí jeho vlastný obal aplikácie. Portál túto značku nemá, preto sa na ňom nič z tohto súboru nepoužije, ani keď niekto otvorí odkaz s pozvánkou.
export const jeTu = () => document.documentElement.dataset.prihlasenie === "kluc";
// Stav zariadenia: „caka“ nová pozvánka čaká na prihlásenie, „1“ kľúč tu je, „0“ zariadenie je odhlásené, nič = ešte nebolo pridané.
const znacka = () => { try { return localStorage.getItem(ZNACKA); } catch { return null; } };
const oznac = hodnota => { try { localStorage.setItem(ZNACKA, hodnota); } catch { /* bez úložiska platí do zatvorenia okna */ } };
export const cakaPrihlasenie = () => jeTu() && znacka() === "caka";
export const jeOdhlasene = () => znacka() === "0";
/* Zariadenie sa odhlásilo v inom okne. */
export function priOdhlaseni(f) { if (jeTu()) addEventListener("storage", u => { if (u.key === ZNACKA && u.newValue === "0") f(); }); }

function sklad(rezim, praca) {
  return new Promise((ano, nie) => {
    const o = indexedDB.open(DB, 1);
    o.onupgradeneeded = () => o.result.createObjectStore(SKLAD);
    o.onerror = () => nie(o.error);
    o.onsuccess = () => {
      const t = o.result.transaction(SKLAD, rezim), v = praca(t.objectStore(SKLAD));
      t.oncomplete = () => { o.result.close(); ano(v && v.result); };
      t.onabort = () => { o.result.close(); nie(t.error); };
    };
  });
}
export const ulozene = () => sklad("readonly", s => s.get(MOJ));
export const mojeId = async () => ((await ulozene()) || {}).id;
/* Zmaže kľúč zariadenia `id`. Keď je tu medzitým iný, vráti false a nechá ho: oneskorená odpoveď starému zariadeniu nesmie zmazať kľúč z novej pozvánky. */
export async function zmaz(id) {
  let zmazane = false;
  await sklad("readwrite", s => { const v = s.get(MOJ); v.onsuccess = () => { if (!v.result || v.result.id === id) { s.delete(MOJ); zmazane = true; } }; });
  if (zmazane) oznac("0");
  return zmazane;
}

const b64url = bajty => btoa(String.fromCharCode(...new Uint8Array(bajty))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
// WebCrypto dá r a s po 32 bajtov za sebou, server čaká DER: čísla bez úvodných núl, pred najvyšším bitom nula.
function der(rs) {
  const cisla = [rs.slice(0, 32), rs.slice(32)].flatMap(cele => {
    const od = cele.findIndex(b => b), c = [...cele.slice(od < 0 ? 31 : od)];
    if (c[0] > 127) c.unshift(0);
    return [2, c.length, ...c];
  });
  return [48, cisla.length, ...cisla];
}

/* `ucel` je „nove“, „pin“ alebo „prihlasenie“, `vyzva` kód z pozvánky alebo výzva servera. */
export async function podpis(ucel, vyzva, zaznam) {
  const {kluc, dom, odtlacok} = zaznam || await ulozene();
  const text = ["redimo-domov-aplikacia/v1", ucel, dom, odtlacok, vyzva].join("\n");
  return b64url(der(new Uint8Array(await crypto.subtle.sign(PODPIS, kluc, new TextEncoder().encode(text)))));
}

async function posli(cesta, polia) {
  const zrus = new AbortController(), stop = setTimeout(() => zrus.abort(), LIMIT);
  try {
    const o = await fetch(cesta, {redirect: "error", method: "POST", cache: "no-store", signal: zrus.signal, headers: {Accept: "application/json"}, body: new URLSearchParams(polia)});
    if (o.status === 423) {
      zamkni?.();
      throw new Error("zamknuté");
    }
    return o;
  } finally { clearTimeout(stop); }
}

/* Pozvánka z adresy, z ktorej hneď zmizne. null = nijaká, false = nedá sa prečítať. */
export function vezmiPozvanku() {
  if (!jeTu() || !location.hash.startsWith("#pozvanka")) return null;
  const polia = new URLSearchParams(location.hash.split("?")[1] || "");
  history.replaceState(null, "", location.pathname + location.search);
  return Object.keys(TVAR).every(k => polia.getAll(k).length === 1 && TVAR[k].test(polia.get(k))) ? {dom: polia.get("dom"), odtlacok: polia.get("odtlacok"), kod: polia.get("kod")} : false;
}

/* Pridá zariadenie k domácnosti. Odpoveď: {ok, sprava}, veta pri odmietnutí je zo servera. */
export async function pridaj({dom, odtlacok, kod}, nazov) {
  let zaznam, verejny;
  try {
    const par = await crypto.subtle.generateKey(EC, false, ["sign"]);
    zaznam = {kluc: par.privateKey, dom, odtlacok};
    verejny = b64url(await crypto.subtle.exportKey("spki", par.publicKey));
    await sklad("readwrite", s => s.put(zaznam, NOVY));  // pozvánka platí raz, preto sa použije, až keď sa kľúč naozaj dá uložiť
  } catch { return {ok: false, sprava: "Toto zariadenie si nevie uložiť kľúč. Aktualizujte, prosím, prehliadač a nepoužívajte súkromné okno."}; }
  try {
    const o = await posli("/zariadenie/nove", {kod, kluc: verejny, podpis: await podpis("nove", kod, zaznam), nazov}), data = await o.json().catch(() => ({}));
    if (!o.ok || !data.id) return {ok: false, sprava: data.sprava || "Zariadenie sa nepodarilo pridať. Požiadajte, prosím, správcu domácnosti o novú pozvánku."};
    await sklad("readwrite", s => { s.put({...zaznam, id: data.id}, MOJ); });
    oznac("caka");
    if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => { /* pri plnom telefóne môže kľúč zmiznúť */ });
    return {ok: true, sprava: ""};
  } catch { return {ok: false, sprava: "Spojenie sa prerušilo. Skúste to, prosím, znova. Ak pozvánka medzitým prestane platiť, požiadajte správcu o novú."}; }
  finally { await sklad("readwrite", s => { s.delete(NOVY); }).catch(() => { /* bez id je nepoužiteľný */ }); }
}

async function skusPrihlasit() {
  for (let i = 0; i < 2; i++) {  // výzva platí minútu, uspaný tablet ju môže raz premeškať
    const zaznam = await ulozene();
    if (!zaznam) return false;
    const v = await posli("/zariadenie/vyzva", {id: zaznam.id});
    if (v.status === 401) { if (await zmaz(zaznam.id)) return false; continue; }  // medzitým sem niekto pridal nový kľúč, skúsi sa ten
    if (!v.ok) throw new Error("výzva " + v.status);
    const {vyzva} = await v.json(), o = await posli("/zariadenie/prihlas", {id: zaznam.id, vyzva, podpis: await podpis("prihlasenie", vyzva, zaznam)});
    if (o.status === 200 && !o.redirected && (await o.json()).ok === true && await mojeId() === zaznam.id) {
      oznac("1");
      return true;
    }
    if (o.status !== 401) throw new Error("prihlásenie " + o.status);
  }
  return false;
}
/* Tiché prihlásenie: true, keď prešlo, false, keď treba novú pozvánku. Výpadok siete je chyba, nie odhlásenie. Kto príde počas neho, čaká na to isté. */
let ide = null;
// Dobiehajúci pokus mohol patriť predošlému zariadeniu.
export async function prihlasNove() {
  if (ide) await ide.catch(() => {});
  return prihlas();
}
export function prihlas() {
  if (!ide) ide = skusPrihlasit().finally(() => { ide = null; });
  return ide;
}
