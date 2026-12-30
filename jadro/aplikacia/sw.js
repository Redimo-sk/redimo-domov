'use strict';
const VYPNUTA = false;
const PAMAT = 'app-482b56634bc8';
const SUBORY = ['/app/', '/app/static/instrument-sans-latin.woff2', '/app/static/vlakna.svg', '/app/s/482b56634bc8/app.css', '/app/s/482b56634bc8/app.js', '/app/s/482b56634bc8/budik.js', '/app/s/482b56634bc8/instaluj.css', '/app/s/482b56634bc8/instaluj.js', '/app/s/482b56634bc8/kamery.js', '/app/s/482b56634bc8/kluc.js', '/app/s/482b56634bc8/merace.js', '/app/s/482b56634bc8/panely.js', '/app/s/482b56634bc8/rozhovor.js', '/app/s/482b56634bc8/spojenie.js', '/app/s/482b56634bc8/stena.js', '/app/s/482b56634bc8/tablet.js', '/app/s/482b56634bc8/telefon.js', '/app/s/482b56634bc8/vlakno.js', '/app/s/482b56634bc8/zaklad.js', '/app/s/482b56634bc8/zariadenie.js'];
self.addEventListener('install', (u) => u.waitUntil(caches.open(PAMAT).then((p) => p.addAll(SUBORY)).then(() => self.skipWaiting())));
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
// Upozornenie príde ako prázdny signál, text si zariadenie vyzdvihne priamo z domu. Rovnako ako na portáli, len otvorí aplikáciu.
async function sprava() {
  try {
    const odber = await self.registration.pushManager.getSubscription();
    const o = await fetch('/upozornenia/sprava', {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/x-www-form-urlencoded'},
      body: 'endpoint=' + encodeURIComponent(odber ? odber.endpoint : '')});
    if (o.ok) { const m = await o.json(); if (m && m.nadpis) return m; }
  } catch (chyba) { /* bez siete ostáva všeobecný text */ }
  return {nadpis: 'Redimo Domov', text: 'Nové upozornenie. Otvorte aplikáciu.', url: '/'};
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
