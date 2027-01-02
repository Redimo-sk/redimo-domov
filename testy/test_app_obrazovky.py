"""Skutočné moduly obrazoviek nad vzorovým domom bez siete a zariadení."""
import base64
import hashlib
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import yaml

from testy.pomoc_moduly import vzor
import kardea_app as app
import kardea_app_dom as kd


KOREN = Path(__file__).resolve().parents[1]
APP = KOREN / "jadro/aplikacia"
VYDANIE, = (APP / "s").iterdir()


def test_vydana_stranka_a_subory():
    sucet = hashlib.sha256()
    for subor in sorted(VYDANIE.iterdir()):
        sucet.update(subor.name.encode() + subor.read_bytes())
    assert VYDANIE.name == sucet.hexdigest()[:12]
    stranka = (APP / "index.html").read_text()
    assert re.search(r'<html [^>]*data-prihlasenie="kluc"', stranka)
    sluzba = (APP / "sw.js").read_text()
    for subor in VYDANIE.iterdir():
        assert "/app/s/" + VYDANIE.name + "/" + subor.name in sluzba
        text = subor.read_text()
        assert not re.search(r'(?<!/app)/static/|:has\(|\binset\s*:|"/(?:prihlasenie|odhlasenie|app/prechod)"', text)
        for obrazok in re.findall(r'/app/static/([\w.-]+)', text):
            assert (APP / "static" / obrazok).is_file()
    zmluva = yaml.safe_load((KOREN / "docs/ROZHRANIE-APP.yaml").read_text())
    assert zmluva["info"]["version"] == "1.5.0"
    stena = zmluva["components"]["schemas"]["Stena"]
    assert "hodiny" not in stena.get("required", [])
    assert {"casovace", "budiky", "pripomienky", "uplne", "zrusit"} <= stena["properties"]["hodiny"]["properties"].keys()
    assert "zrus_casovac" in zmluva["paths"]["/app/rozhovor"]["post"]["description"]
    dom = zmluva["components"]["schemas"]["Dom"]
    for k in ("pasmo", "udaje", "zamok", "pozadie", "poloha", "priebeh", "podorys", "zariadenia", "tablety"):
        assert k not in dom["required"] and dom["properties"][k]["description"]


def test_obrazovky():
    cas = datetime(2024, 1, 2, 12, 0, tzinfo=timezone.utc)
    dom = kd.Dom(vzor(), bytes(32), [])
    p = dom.pohlad(kd.TABLET, cas)
    data = dict(p.popis, v=1, verzia="", cas=int(cas.timestamp() * 1000), stena=p.stena, stavy=p.stavy,
                relacia={"csrf": "", "prava": ["ovladat"]}, spolocny={"tablet": True, "s_pin": []})
    data["domacnost"]["id"] = "vzor"
    beh = subprocess.run(["node", "--experimental-default-type=module", "--input-type=module", "-e", OBRAZOVKY],
                         input=json.dumps(data), text=True, cwd=VYDANIE, timeout=25, check=True, stdout=subprocess.PIPE)
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    dokazy = json.loads(beh.stdout)
    assert len(dokazy) == 4
    for verejny, vyzva, podpis in dokazy:
        assert re.fullmatch(r"[A-Za-z0-9_-]+", podpis)
        decode_dss_signature(base64.urlsafe_b64decode(podpis + "=" * (-len(podpis) % 4)))
        sprava = app.na_podpis("pin", "d_" + "a" * 20, "B" * 42 + "A", vyzva)
        assert app.over_podpis(verejny, podpis, sprava)


OBRAZOVKY = r"""
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
if (!globalThis.navigator) globalThis.navigator = {userAgent: "", platform: "", maxTouchPoints: 0};  // starší Node ho nemá

// Iba prostredie prehliadača. Stav, rozhodovanie aj vykreslenie robia moduly aplikácie.
class Prvok extends EventTarget {
  constructor(tag) {
    super();
    this.tag = tag; this.tagName = tag.toUpperCase();
    this.dataset = {};
    this.atributy = new Map();
    this.deti = [];
    this.style = {setProperty() {}, removeProperty() {}};
    this.classList = {
      add: (...mena) => this.className = [this.className, ...mena].filter(Boolean).join(" "),
      remove: meno => this.className = (this.className || "").split(" ").filter(t => t !== meno).join(" "),
      toggle: (meno, ano) => ano ? this.classList.add(meno) : this.classList.remove(meno)
    };
    this.clientHeight = this.clientWidth = this.scrollWidth = this.scrollHeight = 0;
  }
  get isConnected() { return this === document.body || !!this.parentNode?.isConnected; }
  get children() { return this.deti.filter(x => x instanceof Prvok); }
  get firstElementChild() { return this.children[0]; }
  get lastElementChild() { return this.children.at(-1); }
  get lastChild() { return this.deti[this.deti.length - 1]; }
  get childElementCount() { return this.children.length; }
  get textContent() { return this.deti.map(x => x.textContent ?? x).join(""); }
  set textContent(t) { this.replaceChildren(t); }
  get vidno() { return this.hidden ? "" : this.deti.map(x => x.vidno ?? x).join(""); }
  get hidden() { return this.hasAttribute("hidden"); }
  set hidden(ano) { this.toggleAttribute("hidden", ano); }
  remove() { if (this.parentNode) this.parentNode.deti = this.parentNode.deti.filter(x => x !== this); this.parentNode = null; }
  append(...deti) {
    for (const x of deti) {
      if (x instanceof Prvok) { x.remove(); x.parentNode = this; }
      this.deti.push(x instanceof Prvok ? x : String(x));
    }
  }
  prepend(...deti) { this.replaceChildren(...deti, ...this.deti); }
  replaceChildren(...deti) { this.children.forEach(x => x.remove()); this.deti = []; this.append(...deti); }
  replaceWith(x) { const p = this.parentNode; this.remove(); p.append(x); }
  setAttribute(k,v) { this.atributy.set(k, String(v)); }
  getAttribute(k) { return this.atributy.get(k) ?? null; }
  hasAttribute(k) { return this.atributy.has(k); }
  removeAttribute(k) { this.atributy.delete(k); }
  toggleAttribute(k,a) { if (a) this.setAttribute(k,""); else this.removeAttribute(k); }
  querySelectorAll(q) {
    return this.children.flatMap(x => {
      const sedi = q === x.tag || q === "[data-podlazie]" && x.dataset.podlazie ||
        q.startsWith(".") && x.className?.split(" ").includes(q.slice(1));
      return [...(sedi ? [x] : []), ...x.querySelectorAll(q)];
    });
  }
  querySelector(q) { return this.querySelectorAll(q)[0] || null; }
  closest() { return null; }
  focus() {}
  scrollIntoView() {}
  click() { this.dispatchEvent(new Event("click")); }
  showModal() { this.open = true; }
  close() { this.open = false; this.dispatchEvent(new Event("close")); }
}
const app = new Prvok("div"), html = new Prvok("html"), udalosti = new EventTarget();
html.dataset.prihlasenie = "kluc";
const zaklad = JSON.parse(readFileSync(0, "utf8"));
let data = zaklad, prud, odpoved, telefon = false;
let posun = 0, idObalu, volbaKamery, stavBudika;
Date.now = () => zaklad.cas + posun;
const jas = [], kamera = [], formulare = [], intervaly = new Map(), navratJasu = [];
const pohyb = () => udalosti.dispatchEvent(new Event("app-pohyb"));
const poziadavky = [], volania = [];
const odloz = () => new Promise(r => setImmediate(r));
const pamat = new Map([["app-posledny-stav", JSON.stringify({...zaklad, spolocny:{tablet:false}})]]);
const pam = {getItem: k => pamat.get(k) ?? null, setItem: (k,v) => pamat.set(k,v), removeItem: k => pamat.delete(k)};
let poSpojeni, odhlasit = false;
Object.assign(globalThis, {
  window: globalThis, innerWidth: 1024, innerHeight: 768, location: {hash: "", search: "", pathname: "/app/"},
  document: Object.assign(new Prvok("dokument"), {body: new Prvok("body"), documentElement: html,
    createElement: t => new Prvok(t), createElementNS: (_, t) => new Prvok(t), getElementById: id => id === "app" ? app : null}),
  localStorage: pam, sessionStorage: {getItem: () => null, setItem() {}, removeItem() {}}, matchMedia: () => ({matches: false}),
  addEventListener: (...a) => udalosti.addEventListener(...a), removeEventListener: (...a) => udalosti.removeEventListener(...a),
  setInterval: (f, ms) => intervaly.set(f, ms) && f, clearInterval: f => intervaly.delete(f),
  setTimeout: (f, ms) => { if (ms === 60100) navratJasu.push(f); return 1; }, requestAnimationFrame: f => f(),
  EventSource: class extends EventTarget {
    constructor(url) { super(); prud = this; assert.equal(url, "/app/prud"); poSpojeni?.(); }
    posli(typ, o) { this.dispatchEvent(new MessageEvent(typ, {data: JSON.stringify(o)})); }
    close() {}
  },
  Obal: {stav: () => JSON.stringify({id:idObalu, telefon, kamera: true, domovska: false}),
    noc: (noc, mierne) => jas.push(mierne), pohyb: ano => kamera.push(ano), poloha: () => volania.push("poloha"), pozadie: () => volania.push("pozadie"),
    spravca: (...a) => volania.push(a), spravy: () => volania.push("spravy")},
  fetch: async (url, volby) => {
    poziadavky.push(url);
    if (volby.body) formulare.push([url, Object.fromEntries(volby.body)]);
    const vysledok = url === "/app/dom.json" ? data : url === "/app/dom.json?podorys=1"
      ? {ok: true, domacnost: "vzor", podlazia: [{id: "p", nazov: "Úroveň A", sirka: 100, vyska: 100, izby: []}]}
      : url === "/zariadenie/nove" ? {id:"vzor"}
      : url === "/zariadenie/vyzva" ? {ok:true,vyzva:"vzor"}
      : url === "/zariadenie/prihlas" ? {ok:true}
      : url === "/zariadenie/odhlas" ? {ok:odhlasit}
      : url === "/app/zariadenia" ? {ok: true, miesta: []}
      : url === "/app/zariadenie" ? volbaKamery
      : url === "/app/budik" ? stavBudika
      : url === "/app/rozhovor" && !volby.body ? {ok:true,filmy:[{id:"a",nazov:"Les",skupina:"Tip"}]}
      : url === "/app/dennik" ? {ok:true,riadky:[{cas:1,druh:"Svetlo",pocet:1,preco:"Dom ostal prázdny"}]}
      : url === "/app/rozhovor" ? {ok:false, sprava:"Časovač už dobehol."}
      : url === "/dom/povel" ? odpoved : {ok: false};
    return {ok: true, status: 200, headers: new Headers(), json: async () => structuredClone(vysledok)};
  }
});
document.body.append(app);
await import("./app.js");
await odloz();
const s = await import("./spojenie.js");
const {OBSAH, otvor, spytajSa} = await import("./panely.js");
const {hodina, nastavPasmo} = await import("./zaklad.js");
assert.ok(prud && s.dom.ide);
assert.ok(!pamat.has("app-posledny-stav"));
assert.ok(app.querySelector(".stena"));
assert.doesNotMatch(app.vidno, /Mapa|Hodiny|Odomknúť|Merače|Kde sme/);
const panel = document.body.querySelector(".panel"), otazka = document.body.querySelector(".otazka");
assert.equal(app.querySelector(".s-cas").tag, "time");
otvor("hodiny");
assert.ok(!panel.open);
assert.deepEqual(kamera, []);
assert.deepEqual(jas, [true]);
posun = 5999; pohyb();
assert.deepEqual(jas, [true]);
posun = 6000; pohyb();
assert.deepEqual(jas, [true, false]);
posun += 5999; pohyb();
assert.equal(navratJasu.length, 1);
posun = 65999; s.oznam();
assert.equal(jas.at(-1), false);
posun = 66100; navratJasu.pop()();
assert.equal(jas.at(-1), true);
posun += 5999; pohyb();
assert.deepEqual(jas, [true, false, true]);
for (const k of ["pin","hudba","televizor","kdesme","vec","domacnosti","merace"]) otvor(k);
assert.deepEqual(poziadavky, ["/app/dom.json"]);
prud.posli("ozvena", {cas: zaklad.cas+1});
assert.equal(s.dom.cas, zaklad.cas+1);
prud.posli("ozvena", zaklad.cas);
assert.equal(s.dom.cas, zaklad.cas);
s.dom.stavy.x = {}; s.dom.stena.y = true;
prud.posli("zmena", {prec:["x","y"],cas:zaklad.cas});
assert.ok(!("x" in s.dom.stavy) && !("y" in s.dom.stena));
s.dom.stavy.x = {}; s.dom.stena.x = true;
prud.posli("zmena", {prec:{stavy:["x"]},cas:zaklad.cas});
assert.ok(!("x" in s.dom.stavy) && s.dom.stena.x);

// Do kópie na stene sa nesmú dostať ani vnorené osobné údaje.
const osobne = "Súkromný údaj";
data = {...zaklad, relacia:{...zaklad.relacia,meno:osobne}, spolocny:{tablet:true,s_pin:[{meno:osobne}]},
  izby:[{id:"i",nazov:"Pracovňa",prvky:[]}], stavy:{i:{teplota:21},posta:{popis:osobne}},
  stena:{doma:[{meno:osobne,doma:true}],osoba:false,navsteva:osobne,plan:[],posta:osobne,pozor:[]}};
await s.nacitaj();
posun += 60001;
prud.posli("zmena",{stena:{hodiny:{pripomienky:[{text:osobne}]},plan:[{nazov:osobne,od:"2024-01-02T13:00:00Z"}]},cas:zaklad.cas});
const ulozene = pam.getItem("app-stav-tabletu");
assert.ok(ulozene && !ulozene.includes(osobne));
assert.ok(!("doma" in JSON.parse(ulozene).stena));
assert.equal(s.dom.popis.relacia.meno,osobne);
pam.setItem("app-stav-tabletu",JSON.stringify({...JSON.parse(ulozene),spolocny:{tablet:false}}));
assert.equal(s.zPamate(),false);
pam.setItem("app-stav-tabletu",ulozene);
assert.ok(s.zPamate());
s.oznam();
assert.equal(s.stav(s.dom.popis.izby[0].id).teplota,21);
assert.equal(s.dom.popis.izby[0].nazov,"Pracovňa");
assert.ok(!app.vidno.includes(osobne));

data = {...zaklad, pasmo:"UTC", podorys:1, spolocny:{tablet:true,podlazie:"p",zobrazenie:"prehlad",s_pin:[{osoba:"a",meno:"Správca"}]},
  stena:{pozor:[],budik:{kedy:null,veta:"Budík vypnutý"}}, poloha:true, priebeh:true, zariadenia:true};
await s.nacitaj();
assert.match(app.vidno, /Mapa/);
assert.match(app.vidno, /Odomknúť/);
{
  const pin = OBSAH.pin();
  pin.potom();
  const tlacidla = pin.deti[2].querySelectorAll("button"), hotovo = tlacidla.at(-1);
  for (let i = 0; i < 9; i++) {
    tlacidla[i].click();
    assert.equal(hotovo.disabled, i < 5);
  }
  assert.match(pin.deti[2].vidno, /Zadané číslice: 8/);
}
assert.match(app.vidno, /Budík vypnutý/);
assert.equal(hodina(new Date(zaklad.cas)), 12);
assert.ok(!s.dom.popis.poloha && !s.dom.popis.priebeh && !s.dom.popis.zariadenia);
assert.ok(!poziadavky.includes("/app/dom.json?podorys=1"));
const prazdne = {budiky:[], casovace:[], pripomienky:[], uplne:true};
const nastav = z => prud.posli("zmena", {stena:{hodiny:{...prazdne,...z}}, cas:zaklad.cas});
const budik = {id:"b", nazov:"Ráno", cas:"07:30", dni:"Denne", termin:"", zapnuty:false};
const vypnute = "Nič nie je nastavené, budíky sú vypnuté.";
const nic = "Žiadny budík, časovač ani pripomienka.";
data.asistentka = "Pomocníčka";
data.budik = false;
await s.nacitaj();
nastav({});
const naStene = app.querySelector(".s-cas");
assert.equal(naStene.tag, "button");
assert.match(naStene.getAttribute("aria-label"), /Hodiny/);
const pred = new Set(intervaly.keys());
naStene.click();
assert.ok(panel.open && panel.vidno.includes(nic));
assert.match(panel.vidno, /Pomocníčka, nastav časovač/);
const tik = [...intervaly.keys()].find(f => !pred.has(f) && intervaly.get(f) === 1000);
assert.equal(panel.querySelector(".h-cas").textContent, "12:00:00");
nastav({budiky:[budik]});
assert.ok(panel.vidno.includes(vypnute) && !panel.vidno.includes(nic));
assert.match(panel.vidno, /07:30 · Ráno · vypnutý/);
assert.ok(!poziadavky.includes("/app/budik"));
nastav({budiky:[{...budik,zapnuty:null}]});
assert.match(panel.vidno, /nedostupný/);
assert.ok(!panel.vidno.includes(vypnute));
nastav({uplne:false});
assert.match(panel.vidno, /Pripomienky sa teraz nenačítali/);
assert.ok(!panel.vidno.includes(nic));
const c = {id:"druhy", koniec:zaklad.cas+65000, nazov:"Čaj", kde:"tu"};
const prip = {kedy:"2024-01-02T13:00:00Z", komu:"všetkých", text:"Prestávka"};
nastav({casovace:[c], pripomienky:[prip,{...prip,text:""}], budiky:[budik]});
assert.ok(!panel.vidno.includes(vypnute));
assert.match(panel.vidno, /Prestávka · pre všetkých/);
assert.match(panel.vidno, /Pripomienka pre všetkých/);
assert.doesNotMatch(panel.vidno, /Zrušiť/);
posun += 1000; tik();
assert.equal(panel.querySelector(".h-cas").textContent, "12:00:01");
assert.match(panel.vidno, /00:01:04 · Čaj/);
const oba = {casovace:[{...c,id:"prvy",nazov:"Polievka"},c], zrusit:true};
nastav(oba);
const zrus = () => panel.querySelectorAll(".h-riadok").find(r => r.vidno.includes("Čaj")).querySelector("button").click();
const potvrd = async () => { assert.ok(otazka.open); otazka.returnValue = "ano"; otazka.close(); await odloz(); };
zrus(); otazka.close(); await odloz();
zrus(); nastav({...oba,casovace:[{...c,koniec:c.koniec+1}]}); await potvrd();
assert.ok(!poziadavky.includes("/app/rozhovor"));
nastav(oba); zrus(); await potvrd();
const zrusenia = formulare.filter(([url]) => url === "/app/rozhovor");
assert.equal(zrusenia.length,1);
assert.equal(zrusenia[0][1].zrus_casovac,c.id);
assert.equal(zrusenia[0][1].koniec,String(c.koniec));
assert.match(panel.textContent,/Časovač už dobehol/);
zrus();
prud.posli("zmena",{prec:{stena:["hodiny"]},cas:zaklad.cas});
assert.ok(!panel.open && !otazka.open && !intervaly.has(tik));
assert.equal(app.querySelector(".s-cas").tag,"time");
data.budik = true;
stavBudika = {ok:true, smie:true, verzia:"v", budik_stav:"s", riadky:[budik]};
await s.nacitaj();
nastav({budiky:[budik]});
app.querySelector(".s-cas").click(); await odloz();
panel.querySelector(".h-riadok").querySelector("button").click(); await odloz();
assert.equal(formulare.at(-1)[1].akcia,"b_zapni");
nastav({budiky:[{...budik,zapnuty:true}]}); await odloz();
assert.match(panel.vidno,/Ráno · zapnutý/);
assert.equal(panel.querySelector(".h-riadok").querySelector("button"),null);
panel.close();
idObalu = "vzor";
volbaKamery = {ok:true,zobudenie:true,zmena:1};
s.oznam(); await odloz();
assert.deepEqual(kamera,[]);
data.spolocny.zobudenie = true;
posun += 30001; volbaKamery = {ok:true,zobudenie:true};
await s.nacitaj(); await odloz();
assert.deepEqual(kamera,[]);
posun += 30001; volbaKamery.zmena = 2;
s.oznam(); await odloz();
assert.deepEqual(kamera,[true]);
posun += 30001; volbaKamery = {ok:true,zobudenie:false,zmena:3};
s.oznam(); await odloz();
assert.deepEqual(kamera,[true,false]);
idObalu = undefined;
data.spolocny.zobrazenie = "mapa";
await s.nacitaj(); await odloz();
assert.match(app.vidno, /Hodiny/);
assert.match(app.vidno, /Úroveň A/);
s.oznam();
assert.equal(poziadavky.filter(x => x.endsWith("?podorys=1")).length,1);
assert.ok(OBSAH.domacnost().deti.some(x => x.vidno.includes("Nastavenia Androidu")));
telefon = true;
innerWidth = 390;
data = {...zaklad,spolocny:{tablet:false},relacia:{uloha:"dospely",spravca:true,csrf:""},rozhovor:true};
udalosti.dispatchEvent(new Event("resize"));
await s.nacitaj();
assert.ok(app.querySelector(".telefon"));
assert.ok(!pamat.has("app-stav-tabletu") && !pamat.has("app-posledny-stav"));
assert.match(app.vidno,/Merače/);
assert.ok(app.vidno.includes(data.asistentka));
assert.doesNotMatch(app.vidno,/Kde sme|Beh na pozadí|Odomknúť/);
assert.equal(typeof OBSAH.merace,"function");
data = {...data,podorys:2,poloha:true,pozadie:true,pozadie_spravy:false,zariadenia:true,priebeh:true,
  priprava_tabletu:true,tablety:[{id:"t",nazov:"Tablet",zobudenie:false,nabijanie:"Nabíja sa"}],
  hudba:{kde:[{id:"a"}],co:[{id:"b"}]},televizor:{klavesy:{hore:{nazov:"Hore"}}},
  prvky:{l:{druh:"svetlo",nazov:"Svetlo",smie:true,moznosti:true,svetlo:{biela:[2500,6000],farba:true}}},
  izby:[{id:"i",nazov:"Miestnosť",prvky:["l"]}],stavy:{l:{dostupny:true,zapnuty:false}}};
await s.nacitaj(); await odloz();
const film = OBSAH.rozhovor(), zaznamy = OBSAH.dennik();
await odloz();
assert.ok(film.deti.some(x => x.vidno.includes("Tip · Les")));
assert.ok(zaznamy.deti.some(x => x.vidno.includes("Dom ostal prázdny")));
assert.match(app.vidno,/Kde sme/);
assert.match(app.vidno,/Hudba/);
assert.match(app.vidno,/Televízor/);
assert.ok(poziadavky.includes("/app/zariadenia"));
assert.ok(OBSAH.domacnost().deti.some(x => x.vidno.includes("Zapnúť zobudenie pohybom")));
assert.ok(OBSAH.izba("i").deti.some(x => x.textContent.includes("Ďalšie možnosti")));
assert.deepEqual(volania,[]);
assert.ok(!poziadavky.some(x => /pozadie|poloha|odomkni|moznosti|prihlasenie|odhlasenie/.test(x)));
odpoved = {ok:true,caka:true,ciel:{l:{zapnuty:true}},odoslane:10,udaje:10};
const povel = await s.povel("l","zapni",null,{ocakavam:{zapnuty:true}});
assert.equal(s.prepnut(s.stav("l")),true);
const zmena = udaje => prud.posli("zmena",{stavy:{l:{dostupny:true,zapnuty:true}},udaje,cas:zaklad.cas});
zmena(10);
assert.ok(s.stav("l").caka);
zmena(11);
assert.ok((await povel.vysledok).ok && !s.stav("l").caka);
const prva = spytajSa("Prvá otázka?"), druha = spytajSa("Druhá otázka?");
assert.equal(otazka.querySelector(".o-text").textContent,"Prvá otázka?");
await potvrd();
assert.equal(await prva,true);
assert.ok(otazka.open);
assert.equal(otazka.querySelector(".o-text").textContent,"Druhá otázka?");
otazka.close();
assert.equal(await druha,false);

const {nastavenia} = await import("./dalsiemoznosti.js");
const moznosti = [
  {id:"rezim",typ:"vyber",nazov:"Režim",volby:[["off","Vypnuté"]],potvrd:"Zmeniť režim?"},
  {id:"vypinac",typ:"prepinac",nazov:"Svetlo",hodnota:"on",potvrd:"Zapnúť?"}
];
const odoslane = [];
const moz = nastavenia(async () => ({ok:true,moznosti}),async (n,h) => {
  odoslane.push([n.id,h]); return {ok:true};
});
await moz.obnov();
moz.el.querySelector(".volba").click();
assert.ok(otazka.open && otazka.vidno.includes("Zmeniť režim?"));
otazka.close(); await odloz();
assert.deepEqual(odoslane,[]);
moz.el.querySelector(".volba").click(); await potvrd();
moz.el.querySelector(".d-hlavne").click(); await odloz();
assert.deepEqual(odoslane,[["rezim","off"],["vypinac","off"]]);
moznosti[1].hodnota = "off";
await moz.obnov();
moz.el.querySelector(".d-hlavne").click();
assert.ok(otazka.open && otazka.vidno.includes("Zapnúť?"));
otazka.close(); await odloz();

// Prvé prihlásenie po prijatí pozvánky. Prehliadač už má nový kľúč a čaká na výzvu.
const {pozvanka} = await import("./pridaniezariadenia.js");
const par = await crypto.subtle.generateKey({name:"ECDSA",namedCurve:"P-256"},false,["sign"]);
let zaznam = {id:"vzor",kluc:par.privateKey,dom:"vzor",odtlacok:""};
globalThis.indexedDB = {open() {
  const o = {result:{close() {},transaction() {
    const v = {result:zaznam};
    const t = {objectStore:() => ({get:() => v,delete:() => { zaznam = null; }})};
    queueMicrotask(() => { v.onsuccess?.(); t.oncomplete(); });
    return t;
  }}};
  queueMicrotask(() => o.onsuccess());
  return o;
}};
for (telefon of [false,true]) {
  innerWidth = telefon ? 390 : 1024;
  data = telefon ? {...zaklad,spolocny:{tablet:false},relacia:{uloha:"dospely",csrf:""}} : zaklad;
  pam.setItem("app-kluc","caka");
  const spojene = new Promise(r => { poSpojeni = r; });
  assert.ok(pozvanka());
  await spojene;
  assert.equal(pam.getItem("app-kluc"),"1");
  assert.ok(app.querySelector(telefon ? ".telefon" : ".stena"));
  assert.ok(!html.hasAttribute("data-zakryte"));
  document.hidden = true; document.dispatchEvent(new Event("visibilitychange"));
  document.hidden = false; document.dispatchEvent(new Event("visibilitychange"));
  await odloz();
  assert.ok(!poziadavky.includes("/app/odomkni"));
}
assert.ok(!pamat.has("app-stav-tabletu") && !pamat.has("app-posledny-stav"));
// Účet dospelého. Skúšobný obal odpovedá iba na konkrétnu výzvu.
{
  const obal = globalThis.Obal, povodny = globalThis.fetch;
  let ponuka = {ok:true, mozno:false, nastaveny:false}, vysledok, pridat = true, ma = false;
  let podpisat = false, zabudnute = 0, cakaPin = false, strata = false, prijate = false;
  const zmeny = [], volane = [], potvrdenia = [];
  let vyzva, prijmiPin, chybaVyzvy = false;
  Object.assign(zaznam,{dom:"d_"+"a".repeat(20),odtlacok:"B".repeat(42)+"A"});
  const podpis = detail => udalosti.dispatchEvent(Object.assign(new Event("app-podpis"),{detail}));
  globalThis.fetch = async (url, volby) => {
    const polia = Object.fromEntries(volby.body || []);
    volane.push(url);
    let o;
    if (url === "/zariadenie/vyzva") {
      vyzva = Buffer.alloc(32,volane.length).toString("base64url");
      o = polia.id === zaznam.id && !chybaVyzvy ? {ok:true,vyzva} : {ok:false,chyba:"Výzva zlyhala."};
    } else if (url === "/app/pin/moj") {
      if (polia.akcia === "nastav") prijmiPin?.();
      if (volby.body) { zmeny.push(polia); o = vysledok; }
      else o = ponuka;
    } else if (url === "/relacia.json") o = {zamok:{mozno:true}};
    else if (url === "/app/odomkni") {
      if (polia.akcia === "vyzva") o = {ok:true,volby:{challenge:"zamok"}};
      else {
        if (polia.akcia === "obal_pridaj") {
          zmeny.push(polia);
          ma = prijate;
          if (strata) throw new Error();
        }
        o = {ok:true,zamyka:ma,zamknute:false,pridat,ostava:60};
      }
    } else return povodny(url,volby);
    return {ok:true,status:200,headers:new Headers(),json:async () => o};
  };
  const ucet = async () => { otvor("domacnost"); await odloz(); };
  const tl = nazov => panel.querySelectorAll("button").find(t => t.textContent === nazov);
  const polia = () => panel.querySelectorAll("input").filter(x => x.getAttribute("type") === "password");
  const vypln = (a,b=a) => { const [x,y] = polia(); x.value = a; y.value = b; return [x,y]; };
  const prazdne = dvojica => assert.ok(dvojica.every(x => x.value === ""));
  globalThis.Obal = undefined;
  await ucet();
  assert.doesNotMatch(panel.vidno,/Vlastný PIN|Zámok aplikácie|Účet/);
  ponuka.mozno = true;
  await ucet();
  assert.match(panel.vidno,/v aplikácii v telefóne/);
  assert.equal(polia().length,0);
  assert.ok(!volane.includes("/app/odomkni"));
  globalThis.Obal = obal;
  Object.assign(obal,{
    biometria: () => JSON.stringify({da:true,kluc:ma,tvar:false}),
    podpis(vyzva,novy) {
      if (novy) return podpis(podpisat ? {vyzva,id:"o.vzor",verejny:"verejny",podpis:"novy",nazov:"Telefón",stary:null} : {vyzva,preco:"zrusene"});
      potvrdenia.push([vyzva,novy]);
      podpis({vyzva:"ina",podpis:"iny"});
      if (!cakaPin) podpis(podpisat ? {vyzva,podpis:"miestny"} : {vyzva,preco:"zrusene"});
    },
    zabudniKluc() { zabudnute++; }
  });
  const pred = volane.length;
  s.dom.popis.spolocny.tablet = true;
  await ucet();
  assert.doesNotMatch(panel.vidno,/Vlastný PIN|Zámok aplikácie/);
  assert.ok(!volane.slice(pred).some(x => ["/app/pin/moj","/app/odomkni"].includes(x)));
  s.dom.popis.spolocny.tablet = false;
  s.dom.popis.relacia.uloha = "dieta";
  pridat = false;
  await ucet();
  assert.doesNotMatch(panel.vidno,/Vlastný PIN|Zámok aplikácie/);
  s.dom.popis.relacia.uloha = "dospely";
  pridat = true;
  await ucet();
  assert.match(panel.vidno,/Najprv zapnite zámok aplikácie\.Zámok aplikácieZapnúť zámok odtlačkom/);
  assert.equal(polia().length,0);
  s.brana.zamyka = true;
  await ucet();
  assert.match(panel.vidno,/nevie potvrdiť/);
  assert.equal(polia().length,0);
  ma = true;
  await ucet();
  assert.equal(polia().length,2);
  assert.ok(polia().every(x => x.getAttribute("inputmode") === "numeric" && x.getAttribute("autocomplete") === "off"));
  const vzorPin = "029481";
  for (const a of ["12345","1".repeat(9),"12345a"]) {
    vypln(a); tl("Nastaviť PIN").click(); assert.match(panel.vidno,/Zadajte 6 až 8 číslic/);
  }
  vypln(vzorPin,"111111"); tl("Nastaviť PIN").click(); assert.match(panel.vidno,/nezhoduje/);
  assert.ok(!volane.includes("/zariadenie/vyzva"));
  const vyplnene = vypln(vzorPin);
  document.hidden = true; document.dispatchEvent(new Event("visibilitychange"));
  prazdne(vyplnene);
  document.hidden = false;
  vypln(vzorPin); panel.close(); prazdne(vyplnene);
  await ucet();
  const odosli = async (a, cakamZapis = false) => {
    const zapis = new Promise(r => { prijmiPin = r; });
    const dvojica = vypln(a);
    (tl("Nastaviť PIN") || tl("Zmeniť PIN")).click();
    prazdne(dvojica);
    if (cakamZapis) await zapis;
    await odloz();
  };
  await odosli(vzorPin);
  assert.match(panel.vidno,/zrušili/);
  assert.deepEqual(potvrdenia,[[vyzva,false]]);
  chybaVyzvy = true;
  await odosli(vzorPin);
  assert.match(panel.vidno,/Výzva zlyhala/);
  chybaVyzvy = false;
  const ulozeny = zaznam;
  zaznam = null;
  await odosli(vzorPin);
  assert.match(panel.vidno,/nemá kľúč zariadenia/);
  zaznam = ulozeny;
  assert.equal(potvrdenia.length,1);
  assert.equal(zmeny.length,0);
  podpisat = cakaPin = true;
  await odosli(vzorPin);
  udalosti.dispatchEvent(new Event("pagehide"));
  podpis({vyzva,podpis:"neskory"}); await odloz();
  await odosli(vzorPin);
  ma = false;
  podpis({vyzva,podpis:"miestny"}); await odloz();
  assert.match(panel.vidno,/Najprv zapnite/);
  ma = true;
  assert.equal(zmeny.length,0);
  cakaPin = false;
  vysledok = {ok:false,chyba:"Skúste iné číslice."};
  await odosli(vzorPin,true);
  assert.match(panel.vidno,/Skúste iné číslice/);
  assert.equal(zmeny.at(-1).akcia,"nastav");
  assert.equal(zmeny.at(-1).vyzva,vyzva);
  assert.equal(zmeny.at(-1).pin,vzorPin);
  assert.ok(!panel.vidno.includes(vzorPin) && !JSON.stringify([...pamat]).includes(vzorPin));
  vysledok = {ok:false,chyba:vzorPin};
  await odosli(vzorPin,true);
  assert.ok(!panel.vidno.includes(vzorPin));
  vysledok = {ok:true};
  await odosli(vzorPin+"72",true);
  assert.ok(tl("Zmeniť PIN"));
  tl("Zrušiť PIN").click(); assert.ok(otazka.open); otazka.close(); await odloz();
  await odosli(vzorPin,true);
  assert.equal(zmeny.length,4);
  const verejny = Buffer.from(await crypto.subtle.exportKey("spki",par.publicKey)).toString("base64url");
  assert.deepEqual(potvrdenia.slice(-4),zmeny.map(z => [z.vyzva,false]));
  process.stdout.write(JSON.stringify(zmeny.map(z => [verejny,z.vyzva,z.podpis])));
  ma = s.brana.zamyka = false;
  ponuka = {ok:true,mozno:false,nastaveny:true,toto:true};
  await ucet();
  assert.equal(polia().length,0);
  tl("Zrušiť PIN").click(); otazka.returnValue = "ano"; otazka.close(); await odloz();
  assert.equal(zmeny.at(-1).akcia,"zrus");
  assert.ok(!("pin" in zmeny.at(-1)));
  assert.doesNotMatch(panel.vidno,/Vlastný PIN/);
  ponuka.mozno = true;
  ponuka.nastaveny = false;
  await ucet();
  podpisat = false;
  const zapni = tl("Zapnúť zámok odtlačkom");
  zapni.click(); await odloz();
  assert.equal(zabudnute,1);
  assert.ok(!s.brana.zamyka && !s.brana.zamknute);
  podpisat = true;
  zapni.click(); await odloz();
  assert.equal(zabudnute,2);
  assert.ok(!s.brana.zamyka && !s.brana.zamknute);
  strata = prijate = true;
  zapni.click(); await odloz();
  assert.equal(zmeny.at(-1).akcia,"obal_pridaj");
  assert.deepEqual([zmeny.at(-1).id,zmeny.at(-1).verejny,zmeny.at(-1).podpis],["o.vzor","verejny","novy"]);
  assert.ok(!("vyzva" in zmeny.at(-1)));
  assert.equal(zabudnute,2);
  assert.ok(s.brana.zamyka && !s.brana.zamknute);
  assert.match(panel.vidno,/Zámok aplikácie je zapnutý/);
  assert.ok(tl("Nastaviť PIN"));
  assert.doesNotMatch(panel.vidno,/Najprv zapnite/);
  panel.close();
  globalThis.fetch = povodny;
}
const zrusene = [];
navigator.serviceWorker = {getRegistrations:async () => [{scope:"https://example.org/app/",getNotifications:async () => [],
  pushManager:{getSubscription:async () => ({unsubscribe:() => zrusene.push("vzor")})}}]};
otvor("domacnost");
const odhlas = panel.querySelectorAll("button").find(t => t.textContent === "Odhlásiť");
odhlas.click(); await odloz();
assert.equal(poziadavky.at(-1),"/zariadenie/odhlas");
assert.ok(s.dom.ide && pam.getItem("app-kluc") === "1");
assert.match(panel.vidno,/Zariadenie sa neodhlásilo/);
assert.deepEqual(zrusene,[]);
odhlasit = true;
odhlas.click(); await odloz();
assert.equal(pam.getItem("app-kluc"),"0");
assert.deepEqual(zrusene,["vzor"]);
nastavPasmo("?");
assert.equal(hodina(new Date(zaklad.cas)),new Date(zaklad.cas).getHours());
"""
