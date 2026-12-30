// Ponuka inštalácie. Na každej stránke domova, ktorú človek otvoril v prehliadači telefónu alebo tabletu, sa ukáže sama, kým aplikáciu nemá na ploche.
// Android inštaluje jedným tlačidlom. Kým mu to prehliadač nedovolí, karta ukáže cestu cez jeho menu. Apple tlačidlo nedovoľuje, dostane hneď dva kroky.
(() => {
  const n = navigator, ua = n.userAgent, tu = window.RedimoSubory || document.currentScript.src.replace(/[^/]*$/, "");  // na portáli je tento skript súčasťou portal.js
  const cti = k => { try { return localStorage.getItem(k); } catch (chyba) { return null; } };
  const zapis = (k, h) => { try { if (h === null) localStorage.removeItem(k); else localStorage.setItem(k, h); } catch (chyba) { /* bez úložiska sa ponúkne aj nabudúce */ } };
  const naPloche = () => ["standalone", "fullscreen", "minimal-ui"].some(x => matchMedia("(display-mode: " + x + ")").matches) || n.standalone === true;
  const MA = "app-na-ploche", NIE = "app-ponuka-nie", NOVA = "app-ikona", STARA = "app-stara-ikona", PRVA = "app-prva", POKOJ = 7 * 864e5;
  const apple = /iPhone|iPad|iPod/.test(ua) || n.platform === "MacIntel" && n.maxTouchPoints > 1;
  // Tablet, ktorý si pýta stránky pre počítač, sa za Android nevydáva. Prezradí ho prst.
  const mobil = apple || /Android/.test(ua) || n.maxTouchPoints > 0 && matchMedia("(pointer: coarse)").matches;
  if (window.Obal) return;
  // Ikona z prvých dní otvára portál. Kto si ju vtedy pridal, tomu sa ponúkne, aby otvárala rovno aplikáciu (`app-prva`).
  const okno = naPloche(), vAplikacii = location.pathname.startsWith("/app/"), zAplikacie = () => { try { return sessionStorage.getItem("app-spat"); } catch (chyba) { return null; } };
  if (okno && vAplikacii && /[?&]z=plocha/.test(location.search)) zapis(NOVA, "1");
  const lenStara = () => cti(PRVA) === null && cti(NOVA) === null, stara = okno && !vAplikacii && !zAplikacie() && lenStara();
  if (okno) { zapis(MA, stara ? null : "1"); if (stara) zapis(STARA, "1"); }  // ikona na ploche a prehliadač majú spoločné úložisko
  if (okno && !stara) return;

  let ponuka = null, karta = null, miesto = null, pise = false, stav = cti(STARA) === "1" && lenStara() ? "ikona" : apple ? "kroky" : "zaklad";
  const mozna = () => stara || !naPloche() && cti(MA) !== "1" && (mobil || !!ponuka);
  const vlozene = /; wv\)|FBAN|FBAV|Instagram/.test(ua);  // okno vnútri inej aplikácie inštalovať nevie
  const KROKY = vlozene ? ["Otvorte túto stránku v prehliadači " + (apple ? "Safari." : "Chrome."), "Inštalácia sa tam ukáže sama."]
    : apple ? ["Ťuknite na Zdieľať, štvorček so šípkou nahor.", "Zvoľte Pridať na plochu."]
      : /SamsungBrowser/.test(ua) ? ["Ťuknite vpravo dole na tri čiarky.", "Zvoľte Pridať stránku na a potom Domovská obrazovka."]
        : /Firefox/.test(ua) ? ["Ťuknite v prehliadači na tri bodky.", "Zvoľte Pridať na plochu."]
          : ["Ťuknite vpravo hore na tri bodky.", "Zvoľte Pridať na plochu alebo Inštalovať aplikáciu."];
  // Chrome a Samsung pošlú svoju ponuku, až keď človek na stránke chvíľu je a na niečo ťukne.
  const pocka = !apple && !vlozene && /Chrome/.test(ua);
  const prvok = (znacka, trieda, ...deti) => { const e = document.createElement(znacka); if (trieda) e.className = trieda; e.append(...deti); return e; };
  const tlacidlo = (napis, trieda, akcia) => { const e = prvok("button", trieda, napis); e.type = "button"; e.addEventListener("click", akcia); return e; };
  const zavri = () => { if (karta) karta.remove(); if (miesto) miesto.remove(); karta = miesto = null; };

  function nakresli() {
    if (!karta) return;
    const znak = prvok("img", "in-znak"), hotovo = stav === "ide" || stav === "hotovo";
    znak.src = "/app/static/domov-192.png"; znak.alt = ""; znak.width = znak.height = 52;
    const telo = stav === "kroky" ? prvok("ol", "in-kroky", ...KROKY.map(x => prvok("li", "", x)))
      : prvok("p", "in-veta", stav === "ide" ? "Inštaluje sa. Ikona sa o chvíľu objaví na ploche." : stav === "hotovo" ? "Hotovo. Odteraz ju otvárajte ikonou na ploche." : stav === "ikona" ? "Ikonu na ploche už máte. Odteraz otvorí rovno aplikáciu." : "Otvorí sa jedným ťuknutím a nové verzie si vezme sama.");
    const tlacidla = prvok("div", "in-tlacidla");
    if (stav === "zaklad") tlacidla.append(tlacidlo("Nainštalovať", "in-hlavne", instaluj));
    if (stav === "ikona") tlacidla.append(tlacidlo("Otvoriť aplikáciu", "in-hlavne", () => { zapis(PRVA, "1"); zapis(MA, "1"); location.assign("/app/"); }));
    const nie = dni => () => { zapis(NIE, String(Date.now() + dni * 864e5)); zavri(); };
    if (apple && stav !== "ikona") tlacidla.append(tlacidlo("Už ju mám", "in-vedla", nie(3650)));  // Safari to samo zistiť nevie
    tlacidla.append(hotovo ? tlacidlo("Zavrieť", "in-vedla", zavri) : tlacidlo("Teraz nie", "in-vedla", nie(0)));
    karta.replaceChildren ? karta.replaceChildren() : karta.textContent = "";
    karta.append(znak, prvok("strong", "in-nazov", stav === "hotovo" ? "Redimo Domov je na ploche" : stav === "ikona" ? "Redimo Domov má aplikáciu" : "Nainštalujte si Redimo Domov"), telo);
    if (stav === "kroky" && pocka) karta.append(prvok("p", "in-pocka", "Alebo tu chvíľu ostaňte, tlačidlo Nainštalovať sa ukáže samo."));
    karta.append(tlacidla);
    if (miesto) miesto.style.height = karta.offsetHeight + 24 + "px";
  }

  function vloz() {
    if (!karta) return;
    document.body.append(karta);
    const obsah = document.querySelector("main");
    if (!obsah) return;
    miesto = document.createElement("div");  // koniec stránky, napríklad tlačidlo Prihlásiť, sa tak dá posunúť nad kartu
    miesto.style.height = karta.offsetHeight + 24 + "px";
    obsah.append(miesto);
  }

  async function instaluj() {
    const p = ponuka;
    ponuka = null;
    try {
      if (p) {
        await p.prompt();
        if ((await p.userChoice).outcome === "accepted") stav = "ide";  // kto odmietol, tomu prehliadač ponuku pošle znova
      } else if (n.install) {  // novšie prehliadače otvoria inštaláciu rovno
        await n.install();
        stav = "ide";
      } else stav = "kroky";
    } catch (chyba) { if (chyba.name !== "AbortError") stav = "kroky"; }  // AbortError: človek inštaláciu zavrel
    nakresli();
  }

  function ukaz() {
    if (karta) return;
    karta = prvok("section", "instaluj");
    karta.setAttribute("aria-label", "Inštalácia aplikácie");
    nakresli();
    if (document.querySelector("link[data-instaluj]")) return vloz();
    const styl = document.createElement("link");
    Object.assign(styl, {rel: "stylesheet", href: tu + "instaluj.css"});
    styl.dataset.instaluj = "";
    styl.addEventListener("load", vloz);  // bez štýlu by karta stránku len rozbila
    document.head.append(styl);
  }

  addEventListener("beforeinstallprompt", u => {
    u.preventDefault();
    ponuka = u;
    zapis(MA, null); zapis(STARA, null);  // prehliadač ju ponúka, len keď na ploche nie je
    if (stav === "kroky" || stav === "ikona") stav = "zaklad";
    if (karta) nakresli(); else samo();
  });
  addEventListener("appinstalled", () => { zapis(MA, "1"); ponuka = null; stav = "hotovo"; nakresli(); });
  // Kto začal písať, prihlasuje sa alebo niečo ukladá. Karta odíde a ukáže sa až na ďalšej stránke, políčko ani tlačidlo pod ním neprekryje.
  addEventListener("focusin", u => { if (/^(?:text|password|email|search|tel|url|number|textarea|select-one)$/.test(u.target.type || "")) { pise = true; zavri(); } });

  function samo() {
    if (!pise && mobil && mozna() && Date.now() - (+cti(NIE) || 0) > POKOJ && !/^\/(?:pozvanka|obnova|zaradenie|tablet)$/.test(location.pathname)) ukaz();  // pridávanie zariadenia nič neruší
  }
  // Prehliadač povie aj o aplikácii, ktorú si človek nainštaloval, ale ešte ju z plochy neotvoril.
  if (!okno && n.getInstalledRelatedApps) addEventListener("load", () => n.getInstalledRelatedApps().then(z => {
    if (!z.length) return;
    if (lenStara() && !z.some(x => /\/app\/manifest/.test(x.url))) { zapis(STARA, "1"); stav = "ikona"; return nakresli(); }
    zapis(MA, "1"); zavri();
  }).catch(() => { /* nevie, platia značky */ }));
  window.RedimoInstalacia = {mozna, ukaz: () => { zapis(NIE, null); ukaz(); }};
  samo();
})();
