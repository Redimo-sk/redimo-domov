// asistentke sa dá vetu aj povedať. Mikrofón sa zapne až po ťuknutí a vypne hneď po vete, na pozadí nepočúva nikdy. Text zapíše dom a ďalej ide ako písaný.
import {h, ikona, vymenIkonu, text, skry} from "./zaklad.js";
import {dom, vybav} from "./spojenie.js";

const HZ = 16000, NAJVIAC_S = 20, NAJMENEJ_S = 0.3, TICHO_S = 1.5, BEZ_HLASU_S = 6;
const HLAS_S = 0.2;  // kratší zvuk je ťuknutie alebo buchnutie, nie reč
const ODPOVED_MS = 30000, STRAZ_MS = 200, SPUSTENIE_MS = 6000;
const NIC = "Nič som nezachytila. Skúste to, prosím, znova alebo vetu napíšte.";
const SPOJENIE = "Spojenie sa prerušilo. Skúste to, prosím, znova alebo vetu napíšte.";
const NEJDE = "Mikrofón sa teraz nedá zapnúť. Napíšte to, prosím.";
const PRECO = {NotAllowedError: "Mikrofón nie je povolený. Povolíte ho v nastaveniach, zatiaľ môžete písať.", NotFoundError: "Toto zariadenie nemá mikrofón. Napíšte to, prosím."};

export const daSaHovorit = () => !!(dom.popis.rozhovor_hlas && globalThis.AudioWorkletNode && navigator.mediaDevices && navigator.mediaDevices.getUserMedia);

/* Vzorky z mikrofónu ako WAV: PCM, mono, 16 kHz, 16 bitov. Keď prehliadač nahráva inou rýchlosťou, každá vzorka je priemer tých, ktoré nahrádza. */
export function wav(kusy, hz) {
  const vstup = new Float32Array(kusy.reduce((n, k) => n + k.length, 0)), krok = hz / HZ;
  let kde = 0;
  for (const k of kusy) { vstup.set(k, kde); kde += k.length; }
  const n = Math.min(NAJVIAC_S * HZ, Math.floor(vstup.length / krok)), telo = new ArrayBuffer(44 + 2 * n), d = new DataView(telo);
  const znaky = (od, t) => { for (let i = 0; i < t.length; i++) d.setUint8(od + i, t.charCodeAt(i)); };
  znaky(0, "RIFF"); d.setUint32(4, 36 + 2 * n, true); znaky(8, "WAVEfmt ");
  d.setUint32(16, 16, true); d.setUint16(20, 1, true); d.setUint16(22, 1, true); d.setUint32(24, HZ, true); d.setUint32(28, 2 * HZ, true); d.setUint16(32, 2, true); d.setUint16(34, 16, true);
  znaky(36, "data"); d.setUint32(40, 2 * n, true);
  for (let i = 0; i < n; i++) {
    const od = Math.floor(i * krok), po = Math.max(od + 1, Math.floor((i + 1) * krok));
    let s = 0;
    for (let j = od; j < po; j++) s += vstup[j];
    d.setInt16(44 + 2 * i, Math.round(Math.max(-1, Math.min(1, s / (po - od))) * 32767), true);
  }
  return telo;
}

async function zapis(telo, zrusit) {
  const posli = () => fetch("/app/hlas", {method: "POST", cache: "no-store", signal: zrusit.signal, headers: {Accept: "application/json", "Content-Type": "audio/wav", "X-Portal-CSRF": dom.popis.relacia.csrf}, body: telo});
  const stop = setTimeout(() => zrusit.abort(), ODPOVED_MS);
  try {
    let o = await posli();
    if (o.status === 401 || o.status === 403 && o.headers.get("X-Portal-Chyba") === "csrf") {  // znak relácie sa medzitým vymenil, zopakuje sa to raz
      const {csrf} = await vybav("/relacia.json");
      if (csrf) { dom.popis.relacia.csrf = csrf; o = await posli(); }
    }
    return await o.json();
  } catch { return {ok: false, sprava: SPOJENIE}; }
  finally { clearTimeout(stop); }
}

let straz = null;  // kontrola počúvania, ktoré práve beží
document.addEventListener("visibilitychange", () => { if (straz) straz(); });

const kontext = () => { try { return new AudioContext({sampleRate: HZ}); } catch { return new AudioContext(); } };

/* Tlačidlo a riadok, ktorý je počas počúvania namiesto poľa. `povedane` dostane zapísanú vetu. */
export function mikrofon(pole, posli, povedane) {
  let beh = null;  // jedno počúvanie od ťuknutia po zapísanú vetu
  const znacka = ikona("mikrofon"), napis = h("span", {role: "status"}), vlna = h("span.r-vlna", {"aria-hidden": "true"}, h("i"), h("i"), h("i"), h("i"), h("i"));
  const tlacidlo = h("button.krok.r-mikrofon", {type: "button", "aria-label": "Povedať asistentke", onclick: () => { if (beh) dokonci(); else zacni(); }}, znacka);
  const miesto = h("div.r-pocuvam", {hidden: true}, vlna, napis), sprava = h("p.r-sprava", {role: "status", hidden: true});

  const povedz = (...co) => { sprava.replaceChildren(...co); skry(sprava, !co.length); };
  function ukaz(veta, pocuva = false) {  // bez vety sa zase píše
    for (const el of [pole, posli]) skry(el, !!veta);
    skry(miesto, !veta);
    skry(vlna, !pocuva);
    text(napis, veta);
    vymenIkonu(znacka, pocuva ? "fajka" : "mikrofon");
    tlacidlo.setAttribute("aria-label", pocuva ? "Hotovo, zapísať" : veta ? "Zrušiť" : "Povedať asistentke");
  }
  function vypni(b) {
    if (b.prud) for (const s of b.prud.getTracks()) s.stop();
    if (b.zvuk) b.zvuk.close();
    b.prud = b.zvuk = null;
  }
  function zrus() {
    if (!beh) return;
    const b = beh;
    beh = straz = null;
    clearInterval(b.casovac);
    b.zrusit.abort();
    vypni(b);
    ukaz("");
  }
  const skonci = veta => { zrus(); povedz(veta); };

  // Panel sa zavrel, obrazovka stmavla alebo človek odišiel: nič sa neodošle. Mikrofón mohol vypnúť aj telefón, napríklad pri hovore.
  function skontroluj() {
    const b = beh;
    if (!b) return;
    if (!tlacidlo.isConnected || document.hidden || document.documentElement.hasAttribute("data-noc")) zrus();
    else if (b.mam && !b.od && Date.now() - b.mam > SPUSTENIE_MS) skonci(NEJDE);  // povolenie je, ale zvuk sa nerozbehol
    else if (b.od && !b.zapisuje && (Date.now() - b.od > (NAJVIAC_S + 3) * 1000 || b.prud.getTracks().some(s => s.readyState === "ended"))) skonci(NEJDE);
  }

  async function zacni() {
    povedz();
    // Povolenie dáva stránke server pri otvorení. Tablet, ktorý medzitým niekto odomkol PIN-om, si ju musí otvoriť znova.
    const pravidla = document.featurePolicy;
    if (pravidla && !pravidla.allowsFeature("microphone")) return povedz("Mikrofón sa dá použiť po obnovení obrazovky.", h("button.tl.male", {type: "button", onclick: () => location.reload()}, "Obnoviť"));
    const b = beh = {kusy: [], n: 0, hlas: 0, ticho: 0, sum: 0.004, mam: 0, od: 0, zapisuje: false, zrusit: new AbortController(), casovac: setInterval(skontroluj, STRAZ_MS), zvuk: null, prud: null};
    straz = skontroluj;
    ukaz("Zapínam mikrofón…");
    try {
      b.zvuk = kontext();  // ešte počas ťuknutia, inak by ho Safari nechalo stáť
      const prud = await navigator.mediaDevices.getUserMedia({audio: {echoCancellation: true, noiseSuppression: true, channelCount: 1}});
      if (beh !== b) { for (const s of prud.getTracks()) s.stop(); return; }
      b.prud = prud;
      b.mam = Date.now();
      let zdroj;
      try { zdroj = b.zvuk.createMediaStreamSource(prud); }
      catch { b.zvuk.close(); b.zvuk = new AudioContext(); zdroj = b.zvuk.createMediaStreamSource(prud); }  // Firefox inú rýchlosť než má mikrofón nespojí
      await b.zvuk.audioWorklet.addModule(new URL("mikrofonzvuk.js", import.meta.url).href);
      if (beh !== b) return;
      b.uzol = new AudioWorkletNode(b.zvuk, "mikrofonzvuk");
      b.uzol.port.onmessage = u => prijmi(b, u.data);
      zdroj.connect(b.uzol);
      b.uzol.connect(b.zvuk.destination);  // bez výstupu by ho prehliadač nespustil, hrá z neho len ticho
      if (b.zvuk.state === "suspended") await b.zvuk.resume();
      if (beh !== b) return;
      b.od = Date.now();
      ukaz("Počúvam…", true);
    } catch (chyba) { if (beh === b) skonci(PRECO[chyba.name] || NEJDE); }
  }

  // Čas sa ráta podľa prijatého zvuku. Šum miestnosti sa učí z najtichších chvíľ a rastie pomaly: radšej počúvať o chvíľu dlhšie, než niekomu odseknúť vetu.
  function prijmi(b, kus) {
    if (beh !== b || b.zapisuje) return;
    const hz = b.zvuk.sampleRate, trva = kus.length / hz;
    b.kusy.push(kus);
    b.n += kus.length;
    let s = 0;
    for (const x of kus) s += x * x;
    const sila = Math.sqrt(s / kus.length);
    b.sum = Math.min(sila, Math.max(b.sum, 0.002) * 1.01);
    if (sila > Math.max(0.01, 2.5 * b.sum)) { b.hlas += trva; b.ticho = 0; } else b.ticho += trva;
    vlna.style.setProperty("--hlas", Math.min(1, sila * 7).toFixed(2));
    if (b.n / hz >= NAJVIAC_S || b.hlas >= HLAS_S && b.ticho >= TICHO_S) dokonci();
    else if (b.hlas < HLAS_S && b.n / hz >= BEZ_HLASU_S) skonci(NIC);
  }

  async function dokonci() {
    const b = beh;
    if (!b.od || b.zapisuje) return zrus();  // ešte nepočúva alebo už zapisuje, druhé ťuknutie to zruší
    const hz = b.zvuk.sampleRate;
    if (b.n / hz < NAJMENEJ_S) return skonci(NIC);
    b.zapisuje = true;
    vypni(b);
    ukaz("Zapisujem…");
    const o = await zapis(wav(b.kusy, hz), b.zrusit);
    skontroluj();
    if (beh !== b) return;
    zrus();
    if (o.ok && o.text) povedane(o.text); else povedz(o.sprava || NIC);
  }
  return {tlacidlo, miesto, sprava, zrus};
}
