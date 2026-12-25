# Vydania a aktualizácie

Čo robí domácnosť (`rd/aktualizacia.py`, `rd/vydanie.py`) a ako vydanie vzniká (`nastroje/vydaj.py`).

Podpísané vydania budú až od verzie 1.0, vtedy pribudnú aj verejné kľúče v `rd/kluce`. Dovtedy je v repozitári vývojová verzia bez
podpisu vydania. Číslo má v súbore `VERZIA` a domácnosť sa z nej sama neaktualizuje.

## Číslo verzie
`ROK.MESIAC.PORADIE`, napríklad `2027.2.0`. Vývojové zostavy majú na konci `-vyvoj` a samy do domácností nejdú. Verzia 1.0 je
v dokumentoch meno prvého podpísaného vydania, číslo bude mať v tomto tvare.

**Z vývojovej verzie na vydanie** prejde dom len na výslovný príkaz človeka, časovač to neurobí nikdy. Vývojová zostava je
v poradí tesne pred vydaním s rovnakým číslom. Keď vydania existujú:

1. Do `rd/kluce` v `/opt/redimo-domov` patria verejné kľúče z repozitára Redima. Bez nich nemá dom čím overiť podpis.
2. Do `/etc/redimo-domov/aktualizacie.json` patrí adresa vydaní, napríklad `{"adresa": "https://vydania.example/"}`.
3. `bin/domov sprav 13-odovzdanie` a potom `bin/domov aktualizuj`. Prechod ide ako každá iná aktualizácia, aj so snímkou
   a návratom. Ďalšie vydania už prídu samy.

## Čo obsahuje vydanie
| Súbor | Obsah |
|---|---|
| `redimo-domov-<verzia>.tar.gz` | celý strom vydania, len obyčajné súbory bez odkazov |
| `hlavna.bundle` | vetva `main` Gitu, v ktorej má každé vydanie jediný zápis bez vývojovej histórie |
| `SUPIS.json` | verzia, najstaršia verzia, z ktorej sa dá prejsť, závažnosť, moduly, otázky na súhlas, odtlačok SHA-256 každého súboru, archívu a hlavnej vetvy, odtlačky kľúčov |
| `SUPIS.sig` | podpis súpisu kľúčom Ed25519 |
| `ZMENY.md` | čo sa zmení pre ľudí, jednou až tromi vetami na položku |

Podpísaný je len súpis, všetko ostatné sa overuje podľa odtlačkov v ňom. Podpis overí `openssl`, ktorý je na každom stroji.
Domácnosť to robí sama, ručne sa overuje takto a odtlačok archívu potom musí sedieť so `SUPIS.json`:
```
openssl pkeyutl -verify -rawin -pubin -inkey rd/kluce/KLUC.pub -sigfile SUPIS.sig -in SUPIS.json
```
V archíve je vždy aj licencia, autor a dodatky (`LICENSE`, `NOTICE`, `ADDITIONAL-TERMS.md`, `TRADEMARKS.md`).

### Rovnaká hlavná verzia všade
Domácnosti si medzi sebou ponúkajú zmeny ako rozdiel oproti hlavnej verzii ([SIET.md](SIET.md), Git domu). Preto musia mať
všetky ten istý základ, nie len rovnaké súbory. Nesie ho `hlavna.bundle`:

- Na každé vydanie je v ňom jeden zápis, jeho predchodca je naposledy zverejnené vydanie. Oprava staršieho radu ide preto za
  novšiu verziu. Vývojová história v ňom nie je.
- V súpise je číslo zápisu, jeho presné znenie a SHA-256 celého súboru.
- Domácnosť pred nasadením sama spočíta, aké číslo by mal strom Gitu z rozbaleného archívu, a porovná ho so stromom v zápise.
  Nič z balíka na to nespustí. Keď sa líšia, vydanie odmietne. To isté overí nástroj, inak vydanie nezostaví.
- Po rozbalení ostane súbor vedľa vydania ako `.hlavna-<verzia>.bundle`. Krok `16-git` ho po
  aktualizácii aj po návrate prenesie na stroj `mozog`. Git domu z neho má vetvu `hlavna` a ponuky spoločný základ
  (`jadro/siet/ponuka.py`, `obnov_hlavnu`).

## Kľúče
V `rd/kluce` sú v každom vydaní práve dva verejné kľúče: **používaný** a **záložný**. Ktorý je ktorý, určuje poradie mien,
napríklad `redimo-2027-1.pub` a `redimo-2027-2.pub`.

- Domácnosť prijme podpis hociktorým z dvoch kľúčov, ktoré má v doterajšom vydaní.
- **Prechod na nový kľúč:** vydanie podpísané starým prinesie dvojicu, v ktorej je doterajší záložný a nový kľúč. Ďalšie
  vydanie už podpíše jeden z nich. Vydanie, ktoré neobsahuje ani jeden kľúč, čo domácnosť pozná, nástroj nezostaví
  a domácnosť odmietne: po ňom by už nemala čím overiť ďalšie.
- Keď niektorá podporovaná verzia nový kľúč ešte nepozná, nástroj na to pri podpise zoznamu upozorní.
- **Skúšobný kľúč** má meno, ktoré sa začína slovom `skusobny`. Platí len na počítači, ktorý má v súbore
  `/etc/redimo-domov/skusobny` slovo `ano`. Do ostrého vydania sa nedostane a ostré a skúšobné vydania sa v jednom zozname
  nemiešajú.

Viac je v [rd/kluce/README.md](../rd/kluce/README.md).

## Zoznam vydaní
Domácnosť číta jediný súbor `vydania.json` a jeho podpis `vydania.sig`. Je verejný, bez prihlásenia, a jeho adresa sa
dá zmeniť v nastavení domácnosti.
```json
{"format": 1, "poradie": 12, "vydane": "2027-02-05T18:00:00Z", "plati_do": "2027-03-07T18:00:00Z",
 "vydania": [{"verzia": "2027.2.0", "zavaznost": "bezna", "najstarsia": "2027.1.0", "kanal": "stabilne", "podiel": 10,
   "zmeny": ["Kardea rozumie ďalším vetám o kúrení."], "cesta": "2027.2.0/", "velkost": 1834000,
   "odtlacok_supisu": "<SHA-256 súboru SUPIS.json>", "zapis": "<číslo zápisu v hlavnej vetve>", "kluce": ["<SHA-256 kľúča>"]}]}
```
- Podpis je rovnaký ako pri súpise: Ed25519 nad presnými bajtmi súboru.
- `poradie` len rastie. Domácnosť starší zoznam, než už videla, odmietne.
- Po `plati_do` domácnosť zoznam nepoužije a povie človeku, že sa nevie dostať k aktuálnemu. Redimo zoznam obnovuje
  aspoň raz za dva týždne, aj keď nové vydanie nie je.
- `podiel` je percento domácností, ktoré už smú vydanie nasadiť. Domácnosť si raz vyberie náhodné číslo 0 až 99,
  drží ho u seba a neposiela ho. Bezpečnostné vydanie má vždy podiel 100. Nula zastaví uvoľňovanie funkčného.
- `zapis` a `kluce` potrebuje len nástroj pri ďalšom vydaní, domácnosť sa riadi súpisom.

## Dva druhy vydaní a dva vypínače
| Druh | Čo obsahuje | Predvolene |
|---|---|---|
| bezpečnostné | len opravy bezpečnostných chýb, žiadne nové funkcie | inštaluje sa samo, najneskôr do 24 hodín |
| funkčné | nové funkcie a bežné opravy | inštaluje sa samo, upozornenie deň vopred |

Domácnosť môže každý druh zvlášť vypnúť alebo odložiť o 1 až 14 dní, jednoducho a bez udania dôvodu. Druhy sa navzájom
nezdržia: vypnuté alebo odložené funkčné vydanie nikdy nezastaví bezpečnostnú opravu. Tá preto nesmie potrebovať funkčné
vydanie, ktoré domácnosť nemá, ani priniesť jeho funkcie. Nástroj to stráži a upozorní, ktoré verzie sa k oprave nedostanú.
Bezpečnostné opravy sú vždy zadarmo a povedia, čo opravili a či treba niečo urobiť.

## Čo sa nikdy nezapne samo
Nový tok údajov von, nový poskytovateľ AI, zapnutie kamier, mikrofónov, zámkov alebo rozpoznávania osôb a zmena ceny alebo
podmienok potrebujú **osobitný súhlas domácnosti**. Vydanie smie takú vec priniesť, ale vypnutú.

Časť verzie v `ZMENY.md` má povinný riadok `Súhlas: žiadny`, alebo otázky, na ktoré sa dá odpovedať áno alebo nie. Najnovšia
verzia je v súbore prvá, staršie v ňom ostávajú:
```
## 2027.3.0
Súhlas: pocasie: Smie si dom raz za hodinu pýtať počasie z internetu?; kamery: Chcete zapnúť kamery?
- Kardea vie povedať, či si vziať dáždnik.
```
- `pocasie` je vypínač v kóde: šablóna modulu sa pýta `suhlas("pocasie")`, program `profil.suhlas("pocasie")`. `kamery` je nový
  modul s tým menom. Keď k otázke nie je ani jedno, vydanie sa nezostaví.
- Nový modul s otázkou je po aktualizácii vypnutý, aj keď ho mal profil zapnutý vopred.
- Po nasadení dostane človek jednu otázku. Ďalšiu, ak je, až po odpovedi na prvú. Odpoveď zapíše `bin/domov suhlas <vec>
  ano|nie` do profilu, prejaví sa hneď a dá sa kedykoľvek zmeniť. Bez odpovede ostáva vec vypnutá a všetko ostatné funguje.
- Otázky vydaní, ktoré domácnosť preskočila, sa nestratia. Patria aj k prvej inštalácii.
- Keď vydanie prinesie sieť domácností alebo keď sieť začne posielať viac, pýta sa rovnako. Kým človek nesúhlasí s jej
  obrazovkou, sieť stojí. Aktualizácia sa pre to nevráti.

Zmenu, ktorá niečo citeľne zhorší alebo odoberie, Redimo oznámi vopred a doterajšia verzia ostane použiteľná.

## Podmienky vydania v Redime
1. Kontrola údajov: žiadny údaj skutočnej domácnosti ani tajomstvo, ani v histórii.
2. Cielené testy zmenených častí a nezávislé posúdenie.
3. Inštalácia alebo prechod na čistom stroji.
4. Podpis až po schválení. Podpisový kľúč je v trezore Redima a vydávací nástroj ho nikdy nevypíše.
5. Bezpečnostná oprava vychádza oddelene od nových funkcií, ak sa to technicky dá.
6. `ZMENY.md` vymenuje každý nový tok údajov, poskytovateľa AI a citlivú funkciu. Bez toho sa vydanie nezostaví.
7. Vydané bezpečnostné opravy ostanú na stiahnutie najmenej desať rokov alebo do konca podpory, podľa toho, čo je
   dlhšie.

## Uvoľňovanie
`skusobne` → najmenej tri dni bez zlyhania → `stabilne` po častiach.

- **Bez siete domácností** platí `podiel` zo zoznamu: desatina domácností, polovica, všetky. Mení ho Redimo.
- **So sieťou** si každý dom spočíta sám, či je na rade (`jadro/siet/vydanie.py`, pravidlo je v
  [SIET.md](SIET.md), Od vetiev k verzii). Keď sa vydanie u iných vracia, zastaví sa samo a pokračuje len rozhodnutím centrály.
  Kým o vydaní sieť nevie alebo mlčí, platí `podiel`.
- **Výsledok nasadenia** má len pevné polia: verzia, predošlá verzia, `nasadena`, `vratena` alebo `odmietnuta`, krátky kód
  miesta, kde zlyhalo (napríklad `krok.04-ha`), a trvanie. Dostane ho kanál podpory, ak ho má domácnosť zapnutý. Sám odíde,
  len keď to majiteľ povolil (`bin/domov kanal samo zapnut`), inak počká na jeho schválenie. Zápis do siete domácností
  (`nasadenie`) vie sieť prijať a spočítať, domy ho zatiaľ neposielajú.

## Čo urobí domácnosť
1. Raz za hodinu sa pozrie do zoznamu vydaní.
2. Upozorní človeka, čo sa zmení a kedy: funkčné vydanie deň vopred, bezpečnostné hodinu. Nasadí ho sama, na súhlas nečaká.
   Človek ho môže odložiť alebo daný druh vypnúť.
3. V dennom okne (predvolene 9:00 až 20:00, pole `okno` v `/etc/redimo-domov/aktualizacie.json`), keď doma nebeží poplach, rozhovor
   ani časovač, vydanie stiahne a overí podpis, odtlačky, hlavnú
   vetvu a či naň môže prejsť. Pri chybe skončí a nič nezmení.
4. **Vyskúša nasucho celé nasadenie** z nového vydania: ktoré kroky pôjdu, v akom poradí a čo by každý zmenil. Na strojoch sa
   nezmení nič. Krok, ktorý svoje zmeny povedať nevie, vydanie zastaví, nepreskočí sa. Po troch hodinových pokusoch sa
   vydanie už neskúša a človek sa to dozvie.
5. Urobí snímku strojov a zapamätá si časovače a služby počítača.
6. Spustí kroky novej verzie z jej vlastného priečinka v poradí závislostí. Idú všetky hotové kroky, to, od čoho závisia, a
   nové kroky, ktoré už majú na čom stáť, aj uprostred poradia. Nový krok, ktorý potrebuje človeka, vydanie nezdrží a počká.
7. Skontroluje, či je všetko hotové ako predtým. Patrí k tomu aj reč: krok `09-moduly` skúsi vzorové vety z vydania ladiacou otázkou,
   ktorá nič nevykoná, a chybou je veta, ktorej dom pred zmenou rozumel. **Až potom novú verziu zapne.**
8. Keď čokoľvek z toho neprejde, vráti snímku strojov, časovače aj služby počítača, skontroluje dom a povie to človeku.
   Neúspešnú verziu už sama neskúša.

Keď sa počítač uprostred vypne, po štarte beží stále doterajšia, overená verzia a tá nasadenie vráti. Skúsi sa ešte raz. Ak sa
vypol až po poslednej kontrole, nová verzia sa už len zapne. Prerušiť sa dá aj samotný návrat, dokončí sa pri ďalšom štarte.

Po nasadení dom povie, čo je nové, najviac tromi vetami. Krok, ktorý nefungoval už pred aktualizáciou, sa skúsi tiež, vydanie sa
však preň nevráti a človek sa dozvie, čo ostalo nefunkčné.

Profil domácnosti a jej doplnky aktualizácia nemení, okrem nového modulu, ktorý čaká na súhlas. Zapnúť sa dá len overená
a novšia verzia. Návrat je možný len na verziu, ktorá bežala tesne predtým: prvý deň aj so stavom strojov, potom len programy,
údaje ostanú.

## Príkazy domácnosti
| Príkaz | Čo urobí |
|---|---|
| `bin/domov aktualizacia` | nainštalovaná verzia, čo príde a na čo dom čaká |
| `bin/domov aktualizuj [verzia]` | nasadí vydanie hneď, aj keď je druh odložený; vypnutý druh len s číslom verzie |
| `bin/domov vrat` | späť na predošlú verziu |
| `bin/domov aktualizacie odlozit 7` | odloží funkčné vydania o 1 až 14 dní aj s vydaním aplikácie pre telefóny, opravy idú ďalej |
| `bin/domov aktualizacie odlozit 7 bezpecnostne` | odloží bezpečnostné opravy |
| `bin/domov aktualizacie funkcne vypnut` | vypne alebo zapne (`zapnut`) jeden druh, druhý je `bezpecnostne` |
| `bin/domov suhlas [vec ano\|nie]` | na čo sa verzia pýta a zápis odpovede |
| `bin/domov plan` | celé nasadenie zapnutej verzie nasucho |

Kódy výsledku sú rovnaké ako pri inštalácii.

Vetvu skupiny domácností zapína a vypína `bin/domov vetva` ([SIET.md](SIET.md), Vetvy a hlavná aktualizácia). Kým je zapnutá,
hlavné vydania sa samy neinštalujú, bezpečnostná oprava sa len ponúkne.

## Ako vydanie vznikne
```
python3 -I nastroje/vydaj.py zostav --ref <commit> --vystup <priečinok> --zakazane <súbor> --predosle <predošlé vydanie|nic>
python3 -I nastroje/vydaj.py podpis --vystup <priečinok> --kluc-fd <číslo>
python3 -I nastroje/vydaj.py zoznam --predosly <vydania.json|nic> --vystup <priečinok> --vydanie <priečinok> --podiel 10 --kanal stabilne
python3 -I nastroje/vydaj.py podpis --co zoznam --vystup <priečinok> --kluc-fd <číslo>
```
- `--predosle` je priečinok naposledy zverejneného vydania. Vydanie sa naň naviaže v hlavnej vetve. Do zoznamu sa nedostane
  vydanie, ktorému v nej niektoré zo zverejnených chýba, ani oprava, ktorá by priniesla funkcie.
- Bezpečnostná oprava potrebuje výslovné `--najstarsia`: od ktorej verzie sa na ňu dá prejsť.
- Vydanie na skúšobný počítač sa zostaví s `--skusobne` a skúšobným kľúčom v `rd/kluce`.
- Súkromný kľúč nástroj dostane len ako otvorený súbor (`--kluc-fd`), nikdy nie v argumente ani na disku.

## Dohoda medzi verziami
Aktualizáciu vedie doterajšia verzia, kroky pozná len nová. Preto sa tieto príkazy nesmú zmeniť tak, aby im staršia verzia
prestala rozumieť, pridať pole sa smie. Ku každému pridá staršia verzia ešte `--tento-strom`, spustí sa tak priečinok novej verzie:

- `bin/domov plan --hotove a,b --zname a,b,c --pokazene d --json` → `{"ok", "kroky": [{"id", "nazov", "musi", "novy",
  "chyba", …}]}` v poradí, v akom kroky pôjdu
- `bin/domov sprav <krok> --json` → kód 0 hotové, 3 čaká na človeka, inak chyba
- `bin/domov kroky --json` → `{"kroky": [{"id", "stav"}]}`
- `bin/domov suhlas --json` → `{"cakaju": {"<vec>": "<otázka>"}}`
- časť `rozrobene` súboru `/var/lib/redimo-domov/aktualizacie.json`: nasadenie prerušené až po poslednej kontrole dokončí nová
  verzia, všetko ostatné vráti doterajšia
