'use strict';
const VYPNUTA = false;
const PAMAT = 'app-d44f233dc35e';
const SUBORY = ['/app/', '/app/static/instrument-sans-latin.woff2', '/app/static/vlakna.svg', '/app/static/domov-192.png', '/app/static/domov-odznak-96.png', '/app/s/d44f233dc35e/app.css', '/app/s/d44f233dc35e/app.js', '/app/s/d44f233dc35e/behnapozadi.js', '/app/s/d44f233dc35e/budik.js', '/app/s/d44f233dc35e/dalsiemoznosti.js', '/app/s/d44f233dc35e/domveci.js', '/app/s/d44f233dc35e/instaluj.css', '/app/s/d44f233dc35e/instaluj.js', '/app/s/d44f233dc35e/kamery.js', '/app/s/d44f233dc35e/kartasvetla.js', '/app/s/d44f233dc35e/kdesme.js', '/app/s/d44f233dc35e/kluc.js', '/app/s/d44f233dc35e/mapa.js', '/app/s/d44f233dc35e/merace.js', '/app/s/d44f233dc35e/mikrofon.js', '/app/s/d44f233dc35e/mikrofonzvuk.js', '/app/s/d44f233dc35e/panely.js', '/app/s/d44f233dc35e/pridaniezariadenia.js', '/app/s/d44f233dc35e/priebehdomu.js', '/app/s/d44f233dc35e/rozhovor.js', '/app/s/d44f233dc35e/spojenie.js', '/app/s/d44f233dc35e/stena.js', '/app/s/d44f233dc35e/tablet.js', '/app/s/d44f233dc35e/telefon.js', '/app/s/d44f233dc35e/vlakno.js', '/app/s/d44f233dc35e/zaklad.js', '/app/s/d44f233dc35e/zamok.js', '/app/s/d44f233dc35e/zariadenie.js'];
self.addEventListener('install', (u) => u.waitUntil(caches.open(PAMAT).then((p) => p.addAll(SUBORY.map(cesta => new Request(cesta, {cache: 'reload'})))).then(() => self.skipWaiting())));
self.addEventListener('activate', (u) => u.waitUntil(caches.keys().then((k) => Promise.all(k.filter((x) => x.startsWith('app-') && x !== PAMAT)
  .map((x) => caches.delete(x)))).then(() => self.clients.claim())));
self.addEventListener('fetch', (u) => {
  const a = new URL(u.request.url);
  if (VYPNUTA || u.request.method !== 'GET' || a.origin !== location.origin) return;
  if (u.request.mode === 'navigate' && a.pathname === '/app/') {
    const siet = fetch(u.request).then((o) => { if (o.ok) { const k = o.clone(); caches.open(PAMAT).then((p) => p.put('/app/', k)); } return o; });
    u.respondWith(Promise.race([siet, new Promise((_, x) => setTimeout(x, 1500))]).catch(() => caches.match('/app/').then((o) => o || siet)));
  } else if (SUBORY.includes(a.pathname)) u.respondWith(caches.match(a.pathname).then((o) => o || fetch(u.request)));
});
// Do pamäte sa uloží len dostupnosť služby, nikdy obsah správy ani kľúč.
const SLUZBA = '/app/odber-povoleny';
self.addEventListener('message', u => {
  if (typeof u.data?.upozornenia !== 'boolean') return;
  u.waitUntil(caches.open(PAMAT).then(p => u.data.upozornenia ? p.put(SLUZBA, new Response('1')) : p.delete(SLUZBA)));
});
async function sprava() {
  const nahrada = {nadpis: 'Redimo Domov', text: 'Nové upozornenie. Otvorte aplikáciu.', url: DOMOV};
  try {
    if (!await (await caches.open(PAMAT)).match(SLUZBA)) return nahrada;
    const odber = await self.registration.pushManager.getSubscription();
    if (!odber) return nahrada;
    const o = await fetch('/upozornenia/sprava', {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/x-www-form-urlencoded'},
      body: 'endpoint=' + encodeURIComponent(odber.endpoint)});
    if (o.ok) { const m = await o.json(); if (m && m.nadpis) return m; }
  } catch (chyba) { /* bez siete ostáva všeobecný text */ }
  return nahrada;
}
const DOMOV = '/app/';
async function ukaz(m) {
  for (const z of m.zrusene || []) for (const o of await self.registration.getNotifications({tag: z})) o.close();
  for (const x of [m, ...(m.dalsie || [])]) {
    const volby = {body: x.text, lang: 'sk', icon: '/app/static/domov-192.png', badge: '/app/static/domov-odznak-96.png',
      timestamp: x.cas ? x.cas * 1000 : Date.now(), requireInteraction: x.dolezite === true,
      data: {url: typeof x.url === 'string' && /^[/][a-z]/.test(x.url) ? x.url : DOMOV}};
    if (x.znacka) Object.assign(volby, {tag: x.znacka, renotify: x.ticho !== true, silent: x.ticho === true});
    await self.registration.showNotification(x.nadpis, volby);
  }
}
self.addEventListener('push', (u) => u.waitUntil(sprava().then(ukaz)));
self.addEventListener('notificationclick', (u) => {
  u.notification.close();
  const url = (u.notification.data && u.notification.data.url) || '/app/';
  u.waitUntil(self.clients.matchAll({type: 'window'}).then((okna) => {
    const o = okna.find((x) => new URL(x.url).pathname.startsWith('/app/'));
    if (!o) return self.clients.openWindow(url);
    if (url !== '/app/') o.navigate(url);
    return o.focus();
  }));
});
