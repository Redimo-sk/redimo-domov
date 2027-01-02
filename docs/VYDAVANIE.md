# Vydania a aktualizácie

Čo robí domácnosť (`rd/aktualizacia.py`, `rd/vydanie.py`) a ako vydanie vzniká (`nastroje/vydaj.py`).

Prvé podpísané vydanie má číslo `2026.12.1`. Kým v `rd/kluce` nie sú dva verejné kľúče Redima, domácnosť
aj kontrola kroku `13-odovzdanie` povedia, že vydania ešte nezačali, a nič sa nesťahuje. Vývojová verzia z repozitára má číslo
v súbore `VERZIA` a sama sa neaktualizuje.

## Číslo verzie
Čísla majú tvar `ROK.MESIAC.PORADIE`, napríklad `2026.12.1`, `2026.12.2`, `2027.1.1`.
Porovnávajú sa ako čísla, `2027.1.0` je novšia než `0.9.0`. Vývojové zostavy majú na konci `-vyvoj` a samy do domácností nejdú.
Vývojová zostava je v poradí tesne pred vydaním s rovnakým číslom.

## Kde vydania ležia
Vo verejnom repozitári `github.com/Redimo-sk/redimo-domov`:

| Čo | Kde |
|---|---|
| `vydania.json`, `vydania.sig` | vetva `vydania`, stála adresa `https://raw.githubusercontent.com/Redimo-sk/redimo-domov/vydania/` |
| súbory vydania (archív, `hlavna.bundle`, `SUPIS.json`, `SUPIS.sig`, `ZMENY.md`) | prílohy vydania (Releases) s tagom rovným číslu verzie, napríklad `2026.12.1` |

- Dom sa raz za hodinu pozrie na GitHub, či vyšlo nové podpísané vydanie. GitHub vidí internetovú adresu domácnosti.
  Pred krokom `13-odovzdanie` si človek vyberie všetky aktualizácie, len bezpečnostné alebo žiadne. Bežiaci dom sa raz
  opýta v Home Assistante. Bez odpovede nič nesťahuje, ani keď mu staršia verzia zapísala predvolenú adresu.
- Príkaz `bin/domov suhlas aktualizacie` s voľbou `vsetky`, `bezpecnostne` alebo `ziadne` uloží súhlas do
  `/var/lib/redimo-domov/aktualizacie.json` a oba vypínače do `/etc/redimo-domov/aktualizacie.json`. Adresu `ADRESA_ZOZNAMU` z `rd/vydanie.py` zapíše len pri povolení aktualizácií.
  Vlastnú adresu domácnosti ponechá. Pri voľbe `ziadne` sa ani zoznam vydaní nesťahuje.
- Zoznam nesie podpísané pole `prilohy`, adresu, pod ktorou je `cesta` každého vydania. Pri GitHube je to
  `https://github.com/Redimo-sk/redimo-domov/releases/download/`. Bez neho, alebo keď je adresa miestny priečinok, sú vydania vedľa
  zoznamu.
- GitHub prílohu nevydá hneď, presmeruje na svoj server súborov. Domácnosť presmerovanie nasleduje sama, najviac trikrát a len
  cez HTTPS na `github.com`, `raw.githubusercontent.com`, `objects.githubusercontent.com` a `release-assets.githubusercontent.com`.
  Presmerovanie inam odmietne a nič nestiahne. Dôvera však stojí na podpise, nie na adrese: aj súbor z GitHubu sa použije, len keď
  sedí s podpísaným súpisom.
- Keď GitHub nejde, vydanie je chybné alebo podpis nesedí, domácnosť beží ďalej na svojej verzii, skúša to každú hodinu a človeku to
  povie jednou vetou po troch dňoch, potom najviac raz za týždeň.

## Z vývojovej verzie na vydania
Z verzie `0.1.0-vyvoj` prejde dom na `2026.12.1` len na výslovný príkaz človeka. Pri zostavení prvého vydania ostáva
`--najstarsia 0.0.0`, takže prechod je povolený. Časovač vývojovú verziu sám nenahradí.

Ak starý dom ešte nemá kľúče ani príkaz na uloženie odpovede, človek si po prečítaní otázky vyššie môže vybrať všetky
aktualizácie a ako `root` na počítači s Proxmoxom spustiť nasledujúci postup. Už stiahnutím nástroja GitHub uvidí internetovú
adresu. Pri voľbe „žiadne“ nič nespúšťajte. Pri voľbe „len bezpečnostné“ nahraďte `vsetky` slovom `bezpecnostne`.
Prvé vydanie je bežné, preto jeho jednorazovú inštaláciu žiadate výslovne číslom verzie.
```
d=$(mktemp -d) && curl -fsSL --proto =https --proto-redir =https https://github.com/Redimo-sk/redimo-domov/archive/refs/tags/2026.12.1.tar.gz | tar -xz -C "$d" --strip-components=1 &&
  python3 -I -B "$d/bin/domov" suhlas aktualizacie vsetky --tento-strom &&
  python3 -I -B "$d/bin/domov" aktualizuj 2026.12.1 --tento-strom
rm -rf "$d"
```
- Funguje rovnako v domácnosti, ktorá má `/opt/redimo-domov` z archívu so súborom `VERZIA`, aj v takej, ktorá ho stiahla cez `git`.
  Priečinok inštalácie nemení.
- Zdroj zo značky vydania prichádza z toho istého repozitára a cez HTTPS ako pri inštalácii. Z neho beží len samotná aktualizácia s
  kľúčmi a adresou vydaní. Do domácnosti sa nasadí až vydanie stiahnuté z príloh, overené podpisom, odtlačkami a hlavnou vetvou,
  vyskúšané nasucho a so snímkou strojov. Pri chybe sa všetko vráti.
- Domácnosti s vývojovou verziou, ktorá už má kľúče a súhlas s aktualizáciami, stačí `bin/domov aktualizuj`.
- Strom z `git`, ktorý je novší než posledné vydanie (napríklad `2027.1.1-vyvoj` proti `2026.12.1`), počká na ďalšie vydanie. Príkaz to
  povie a nič nezmení.
- Kým vydania nezačali, príkaz to povie a nič nestiahne.
- Návrat je ako po každej aktualizácii: `bin/domov vrat` vráti vývojovú verziu, z ktorej dom prišiel.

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
 "prilohy": "https://github.com/Redimo-sk/redimo-domov/releases/download/",
 "vydania": [{"verzia": "2027.2.0", "zavaznost": "bezna", "najstarsia": "2027.1.0", "kanal": "stabilne", "podiel": 10,
   "zmeny": ["Asistentka rozumie ďalším vetám o kúrení."], "cesta": "2027.2.0/", "velkost": 1834000,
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
| Druh | Čo obsahuje | Po zapnutí |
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

Časť verzie v `ZMENY.md` má povinný riadok `Súhlas: žiadny`, alebo otázky na súhlas. Aktualizácie majú tri možnosti, ostatné otázky áno alebo nie. Najnovšia
verzia je v súbore prvá, staršie v ňom ostávajú:
```
## 2027.3.0
Súhlas: pocasie: Smie si dom raz za hodinu pýtať počasie z internetu?; kamery: Chcete zapnúť kamery?
- Asistentka vie povedať, či si vziať dáždnik.
```
- `pocasie` je vypínač v kóde: šablóna modulu sa pýta `suhlas("pocasie")`, program `profil.suhlas("pocasie")`. `kamery` je nový
  modul s tým menom. Keď k otázke nie je ani jedno, vydanie sa nezostaví.
- Nový modul s otázkou je po aktualizácii vypnutý, aj keď ho mal profil zapnutý vopred.
- Voliteľné možnosti z `jadro/kardea/bin/kardea_suhlasy.py` patria do `bin/domov suhlasy`. Ich kľúče nepridávajte
  medzi jednotlivé otázky v riadku `Súhlas:`. Ak iné otázky nepribudli, uveďte `Súhlas: žiadny`.
  Ako prvú odrážku vydania s ponukou dajte vetu „Pribudli možnosti pre telefón, hlas a domácnosť, ktoré sú predvolene
  vypnuté a nájdete ich v `bin/domov suhlasy`.“ Tak ju oznámi aj starší aktualizátor. Ponuka nevstupuje do poľa `cakaju`.
- Pri samostatných otázkach dostane človek po nasadení jednu otázku. Ďalšiu, ak je, až po odpovedi na prvú. Odpoveď zapíše `bin/domov suhlas <vec>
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
1. Po súhlase sa raz za hodinu pozrie do zoznamu vydaní.
2. Upozorní človeka, čo sa zmení a kedy: funkčné vydanie deň vopred, bezpečnostné hodinu. Povolené vydanie nasadí sama.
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
   Ak už domácnosť používa doklad o odovzdaní, krok 13 ho obnoví aj pri čakaní na človeka. Pri návrate sa doklad
   vytvorí zo stromu vrátenej verzie. Samotné prepísanie dokladu nepotvrdí súhlas ani neodoberie prístup agentovi.
   Výsledok odovzdania ukáže `bin/domov over 13-odovzdanie`. Pri prvom prechode zo staršej verzie môže jej hlásenie
   o aktualizácii uviesť čakanie medzi nevyriešenými krokmi.
7. Na dokončenie inštalácie balíkov počká spolu najviac desať minút. Potom skontroluje, či je všetko hotové ako predtým,
   aj keď inštalácia ešte beží. Samotná prebiehajúca inštalácia o návrate verzie nerozhoduje.
   Kontrola zahŕňa aj reč. Krok `09-moduly` skúsi vzorové vety z vydania ladiacou otázkou,
   ktorá nič nevykoná, a chybou je veta, ktorej dom pred zmenou rozumel. **Až potom novú verziu zapne.**
8. Keď čokoľvek z toho neprejde, vráti snímku strojov, časovače aj služby počítača, skontroluje dom a povie to človeku.
   Neúspešnú verziu už sama neskúša.

Keď sa počítač uprostred vypne, po štarte beží stále doterajšia, overená verzia a tá nasadenie vráti. Skúsi sa ešte raz. Ak sa
vypol až po poslednej kontrole, nová verzia sa už len zapne. Prerušiť sa dá aj samotný návrat, dokončí sa pri ďalšom štarte.

Po nasadení dom povie, čo je nové, najviac tromi vetami. Krok, ktorý nefungoval už pred aktualizáciou, sa skúsi tiež, vydanie sa
však preň nevráti a človek sa dozvie, čo ostalo nefunkčné.

Profil domácnosti a jej doplnky aktualizácia nemení, okrem nového modulu, ktorý čaká na súhlas. Zapnúť sa dá len overená
a novšia verzia. Vrátiť sa dá len na verziu, ktorá bežala tesne predtým.

**Návrat zo snímky zmaže všetko, čo na troch strojoch pribudlo od jej vytvorenia**, aj nové heslá, zariadenia a históriu.
Kým je snímka dostupná (spravidla prvý deň), `bin/domov vrat` ukáže jej čas a počká, kým človek vo svojom termináli napíše
`áno`. Bez terminálu alebo potvrdenia skončí s kódom 3. Ak chcete zachovať dnešné údaje, použite `bin/domov vrat --len-programy`.
Vtedy si dom urobí novú snímku a vráti len programy. Rovnako postupuje po odstránení starej snímky.
Pri neúspešnej aktualizácii sa dom vráti sám bez otázky.

## Príkazy domácnosti
| Príkaz | Čo urobí |
|---|---|
| `bin/domov suhlas aktualizacie vsetky` | povolí oba druhy, ďalšie možnosti sú `bezpecnostne` a `ziadne` |
| `bin/domov aktualizacia` | nainštalovaná verzia, čo príde a na čo dom čaká |
| `bin/domov aktualizuj [verzia]` | nasadí vydanie hneď, aj keď je druh odložený; vypnutý druh len s číslom verzie |
| `bin/domov vrat` | späť na predošlú verziu, pri dostupnej snímke po potvrdení aj s údajmi z jej času |
| `bin/domov vrat --len-programy` | vráti programy na predošlú verziu a zachová dnešné údaje |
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

### Vydanie na GitHub
Všetky štyri kroky naraz urobí `github`. Kľúč podpíše vydanie aj zoznam, deskriptor preto musí byť súbor, nie rúra:
```
python3 -I nastroje/vydaj.py github --ref <commit> --zakazane <súbor> --predosle <predošlé vydanie|nic> \
    --predosly <vydania.json z vetvy vydania|nic> --podiel 10 --kanal stabilne --kluc-fd <číslo> --vystup <prázdny priečinok>
```
1. Vo výstupe je `prilohy/<verzia>/` a `vetva/`. Pred koncom ho prečíta kód domácnosti: podpis zoznamu, adresu príloh, cestu
   rovnú tagu, súpis podľa zoznamu, podpis súpisu, archív, hlavnú vetvu a kľúče. Keď niečo nesedí, priečinok zmaže a nič
   nenahráva.
2. Na GitHube vznikne vydanie s tagom `<verzia>` na commite vydania a prílohami z `prilohy/<verzia>/`.
3. Až potom pôjde `vetva/vydania.json` a `vetva/vydania.sig` do koreňa vetvy `vydania`. V opačnom poradí by domácnosti videli
   vydanie, ktoré sa ešte nedá stiahnuť.
4. Zoznam treba obnoviť aspoň raz za dva týždne aj bez nového vydania (`zoznam` bez `--vydanie`, podpis, nahrať do vetvy).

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
