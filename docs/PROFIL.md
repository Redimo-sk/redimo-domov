# Profil domácnosti

Profil je priečinok so štyrmi JSON súbormi. Jadro (`jadro/kardea/`) číta údaje
len odtiaľto – rovnaký kód beží v každej domácnosti. Prednastavená cesta je
`/etc/kardea/domacnost/`, premenná prostredia `KARDEA_DOMACNOST` ju prepíše.
Vzorová (vymyslená) domácnosť je v `domacnost-vzor/`.

## Súbory

| Súbor | Obsah |
|---|---|
| `domacnost.json` | identita domácnosti, asistentka, osoby, zapnuté moduly |
| `stroje.json` | adresy a porty strojov (`ha`, `mozog`, `agenti`, ďalšie voľné) |
| `miestnosti.json` | zoznam miestností a ich prepojenie na oblasti v Home Assistant |
| `roly.json` | vlastné pomenovania entít (kľúč → entity_id alebo zoznam) |

## Polia `domacnost.json`

| Pole | Pravidlo |
|---|---|
| `verzia` | musí byť `1` |
| `id` | `^[a-z0-9][a-z0-9-]{2,31}$` |
| `nazov`, `casove_pasmo` | neprázdny reťazec, napr. `Europe/Bratislava` |
| `jazyk` | len `"sk"` |
| `asistent` | nepovinné; `meno` asistentky a `vybrala_sama`: `true`, keď si ho vybrala sama, inak `false`; bez neho platí staršie platné alebo predvolené meno, pravidlá sú v časti Meno asistentky |
| `asistentka` | `budiace_slovo`, `oslovovanie`: `vykanie`/`tykanie`; `meno` je len v starších profiloch a pri chýbajúcom poli `asistent` sa tiež kontroluje |
| `osoby` | zoznam: `id` (`^[a-z0-9_]{2,24}$`), `meno`, `oslovenie`, `rola` (`vlastnik`/`dospely`/`dieta`/`host`), `pritomnost` (entity_id alebo `null`); aspoň jeden `vlastnik`; id bez duplicít |
| `moduly` | meno známeho modulu → `true`/`false`; známe: hlas, svetla, hudba, budik, rano_vecer, kurenie, portal, pamat, kamery, tv, zavlaha, agenti, kanal, odchod (odchod a príchod), dohlad (upozornenia na vodu, mrazničku, batérie, okná, výpadky a spotrebu), siet (sieť domácností), samokontrola (či hlas funguje a čo v dome nejde), nakup (nákupný zoznam), casovac (minútky), spotrebice (práčka, sušička, umývačka, vysávač), vzduch (vlhkosť, ventilátor, čistička), otazky (odpovede na bežné otázky bez AI), pritomnost (kto je doma aj podľa telefónu v domácej sieti), ucenie (učenie z nepochopených viet), pocasie (výstrahy a merania zo stanice), prosba (pomoc doma), odkazy, filmy; čo z nich zapne návrh, je v časti Čo navrhne program; vlastný modul domácnosti sa volá `doplnok_<meno>`, pozri [MODULY.md](MODULY.md), časť Doplnky |
| `miesta` | nepovinné; zoznam `{ id, nazov, kde, opis }`: domov a ďalšie miesta, o ktorých sa hovorí, napríklad chata; `opis` je jedna veta alebo `null` |
| `citlive` | nepovinné; o čo smie hlas a AI požiadať, kto to potvrdí a v akých hraniciach je teplota, pozri nižšie |
| `suhlasy` | nepovinné; odpovede na otázky, ktoré prišli s novou verziou ([VYDAVANIE.md](VYDAVANIE.md)): vec → `true`, `false`, alebo `null`, kým človek neodpovie. Zapisuje ich `bin/domov suhlas`. Čo nie je `true`, to je vypnuté |

### Citlivé zariadenia (`citlive`)

Zlý prepis alebo cudzí hlas za dverami nesmie odomknúť dom, otvoriť garáž ani vypnúť alarm. Hlas a AI preto citlivé
zariadenia nikdy neovládajú priamo. Hodnota `true` znamená len to, že o ne smú **požiadať**.

- **Potvrdí človek:** odomknúť, otvoriť bránu, garáž či vodu, poliať záhradu, vypnúť alarm, zapnúť bojler, kotol či saunu.
  Žiadosť príde do telefónu oprávnenej osoby, platí raz a najviac 60 sekúnd. Vypnúť sa to nedá.
- **Stačí povedať:** zamknúť, zapnúť alarm, zatvoriť vodu alebo plyn, vypnúť ohrev. Bránu len vtedy, keď je v
  `brany_s_ochranou`.
- **Nikdy:** otvoriť plyn. Zariadenie, ktoré si pýta kód, treba obslúžiť na ňom, kód sa nikde neukladá.

| Pole | Čo doň patrí | Keď chýba |
|---|---|---|
| `zamky` | smie hlas požiadať o zámky | `false` |
| `brany` | garážové a vjazdové brány, dvere na motor a ich tlačidlá | `false` |
| `alarm` | alarm a siréna | `false` |
| `kamery` | kamery; žiadosti pre ne zatiaľ nie sú, preto povolenie nič nemení | `false` |
| `ventily` | uzávery vody a plynu, polievanie záhrady | `false` |
| `ohrev` | bojlery, kotly, sauny a každé kúrenie, ktoré nestráži poistka teploty | `false` |
| `brany_s_ochranou` | zoznam entít `cover.…`: motorové brány, ktoré sa pred prekážkou samy zastavia; len tie smie hlas zatvoriť | `[]`, žiadna |
| `potvrdzuju` | zoznam `id` osôb, ktoré okrem správcov (rola `vlastnik`) smú žiadosť potvrdiť v telefóne | `[]`, len správcovia |
| `zariadenia` | čo ovláda zariadenie, z ktorého mena to nevidno: `{"switch.kanal_1": "ohrev", "switch.kanal_2": "bezne"}`; druh z tejto tabuľky (`zamky` až `ohrev`) alebo `bezne` | `{}`, platí odhad podľa mena |
| `teplota` | `najmenej` a `najviac`: celé čísla 5 až 30 °C, `najmenej` je nižšie; `mraz`: `true`/`false`, ochrana pred zamrznutím | `7`, `26` a `true` |

Hranice `teplota` platia len pre izbové kúrenie a klimatizáciu: pre zariadenie, ktorému sa dá nastaviť najviac
25 až 35 °C, v dome so stupňami Celzia. Kotla, bojlera, sauny ani chladničky sa poistka teploty nikdy nedotkne.
Kúrenie s iným alebo neznámym najvyšším nastavením preto patrí medzi `ohrev` a hlasu sa neponúkne. Patrí tam aj kúrenie
s menom kotla, bojlera či sauny; izba „Kotolňa“ nie.

`zariadenia` hovorí, čo je na vypínači, z ktorého mena to nevidno, v Home Assistante aj na stroji `mozog`. Citlivosť len pridáva:
hodnota `bezne` znamená „nič citlivé na ňom nie je“, ale zariadenie s menom, typom alebo obsahom brány, zámku, alarmu či kotla
hlasu neodkryje. Keď sa volá ako brána a brána to nie je, premenujte ho v Home Assistante. Zámky, alarmy, sirény, kamery,
uzávery a ohrievače vody (`lock`, `alarm_control_panel`, `siren`, `camera`, `valve`, `water_heater`) sem nepatria, citlivé sú vždy.

Termostat, ktorý zapína kotol, izbové kúrenie nie je, hoci sa dá nastaviť najviac 35 °C: spoločný kotol sa cez neho
spúšťa práve vysokou teplotou. Uveďte ho v `roly.json` v role `kurenie.kotol`. Poistky teploty vynechajú túto rolu aj
každé zariadenie s menom kotla, bojlera alebo sauny (kotolňa je miestnosť, tá sa ráta ako izba). Zároveň patrí medzi `ohrev`,
takže ho hlas ani AI sami nezapnú.

Vypínač v role `zavlaha.okruhy` alebo `zavlaha.hlavny` púšťa vodu, preto patrí medzi `ventily`, aj keď sa volá inak. Okruh
závlahy hlas samostatne neotvorí ani na potvrdenie, voda by nemala koniec. Púšťa ho len modul závlaha povelom „polej záhradu“.

### Ochrana pred zamrznutím

Keď v miestnosti nameria izbové kúrenie menej než 7 °C a nekúri (je vypnuté, chladí, alebo má cieľ pod 7 °C), dom ho
zapne na 7 °C, a keď je `najmenej` vyššie, na `najmenej`. Kontroluje to raz za 5 minút a ten istý termostat dostane povel
najviac raz za 30 minút. Správu o tom, kde, koľko nameralo a čo urobil, pošle do telefónov, o tej istej miestnosti
najviac raz za deň. Kde kúrenie zapnúť nevie, len upozorní.

Vypnúť ju smie len človek v profile: `"teplota": {"mraz": false}`. Je to pre dom s vypustenou vodou, napríklad chatu
odstavenú na zimu, kde nemá čo zamrznúť a kúrenie by len míňalo. Po zmene spustite krok `09-moduly`. V Home Assistante
prepínač nemá a hlas ani AI ju vypnúť nesmú.

**Na čo sa nedá spoľahnúť:**

- Funguje, len keď beží Home Assistant, kúrenie je dostupné a má z čoho kúriť (elektrina, plyn, batéria v hlavici).
  Nenahrádza protimrazovú ochranu kotla. Keď je kúrenie zapnuté a miestnosť sa aj tak ochladí pod 7 °C, len upozorní, že
  treba skontrolovať kotol a hlavicu.
- Chráni len miestnosti, kde teplotu meria samo izbové kúrenie. Samostatné snímače teploty nesleduje.
- Teplota, ktorú zariadenie neohlásilo viac než 24 hodín, je neznáma. Dom sa o ňu neopiera a raz za týždeň povie, ktorá
  hlavica sa neozýva. Po reštarte Home Assistanta sa stará hodnota môže deň tváriť ako čerstvá.
- Niektoré hlavice s vybitou batériou hlásia ďalej poslednú teplotu. Keď sa týždeň ani raz nezmení, dom na to upozorní, ale
  chráni podľa nej ďalej.

Kto môže potvrdiť: osoba potrebuje v Home Assistante vlastný účet, ten má byť priradený jej osobe (Nastavenia, Ľudia) a
rovnakým účtom má byť prihlásená aplikácia v telefóne. `pritomnost` v profile musí byť táto osoba (`person.…`) alebo
zariadenie, podľa ktorého sa sleduje. S modulom `pritomnost` má to byť osoba: telefón v domácej sieti pribudne k nej, nie k
zariadeniu. Bez telefónu sa dá potvrdiť tlačidlom vnútri z roly `potvrdenie.tlacidlo` (`event`
alebo `binary_sensor`) v miestnosti, kde má dom čím hovoriť. Tlačidlo musí patriť skutočnému prístroju: vypočítané
(šablóna, skupina, prah) ani softvérové nepotvrdí nič a dom to povie v Opravách aj v `bin/domov over 08-hlas`. Keď nemôže
potvrdiť nikto, žiadosť sa neprijme.

Strážia to dve vrstvy. V Home Assistante beží strážca (integrácia `redimo_domov`), ktorý pri každom povele hlasu a AI znova
zistí, či je zariadenie citlivé. Keď po aktualizácii Home Assistanta prestane platiť, stiahne citlivé z ponuky a povie to
v Opravách aj v `bin/domov over 08-hlas`. Druhou vrstvou je stroj `mozog`, ktorý ponuku kontroluje zvonka. Nastavenie
strážcu vzniká z profilu; po jeho zmene spustite krok `08-hlas`, Home Assistant sa pri tom reštartuje. Vlastné automatizácie
so spúšťačom Veta, ktoré citlivé zariadenie ovládajú samy, Redimo Domov nemení, ale upozorní na ne.

Keď vaša automatizácia na zmenu zariadenia odomyká, otvára, vypína alarm alebo zapína ohrev, strážca hlasu nedá ani to
zariadenie, ktoré ju spúšťa, napríklad `input_button.prichod`. Zamknúť, zavrieť, zapnúť alarm a vypnúť ohrev je v poriadku.
Keď do automatizácie nevidí (príkaz, udalosť, šablóna), zoberie hlasu len pomocníka a tlačidlo, nie svetlo. Vymenuje ich
`bin/domov over 08-hlas`.

Krok `08-hlas` stiahne citlivé zariadenia z ponuky pre hlas, aj tie povolené. Ku kamere patria aj vypínače a tlačidlá na tom
istom prístroji, napríklad detekcia, nahrávanie a súkromný režim. Rovnako scény, skupiny a skripty, ktoré ich
ovládajú alebo na ne ukazujú názvom. Pri skripte číta, čo naozaj robí, aj cez ďalšie skripty a predlohy, a pri
každom stiahnutom povie dôvod. Skript, ktorý vyberá zariadenie šablónou, spúšťa príkaz mimo Home Assistanta alebo
sa nedá prečítať, je neistý a hlas ho nedostane. Výnimkou sú skripty zapnutých modulov, ktoré na to modul určil: tie
overilo vydanie a strážca ich pustí, len kým sa ich obsah v Home Assistante nezmení. To isté platí pre automatizácie, hlas by vedel vypnúť aj tú, ktorá
stráži vodu. Čo program nevie určite zaradiť, berie ako citlivé a vypíše to.
Platí to aj neskôr: keď skriptu pribudne brána alebo zariadenie premenujete na „Brána“, do 5 minút ho hlasu zoberieme
a povieme to.

### Nové zariadenie

Zariadenie, ktoré pribudne v Home Assistante, si všimne integrácia `redimo_domov` sama, zvyčajne do minúty a najneskôr do piatich.
Bezpečné z druhov, ktoré Home Assistant ponúka predvolene (svetlá, zásuvky, rolety, izbové kúrenie, snímače), hlas hneď pozná
podľa mena. Správcovi príde do telefónu jedna otázka, v ktorej je miestnosti; tá istá čaká v Home Assistante v časti Opravy a dá
sa na ňu odpovedať aj hlasom. Po odpovedi:
- zariadenie patrí do miestnosti a hlas ho ovláda aj podľa nej,
- stroj `mozog` ho do minúty zapíše do rolí v `roly.json` a nasadí moduly, ktoré ho použijú. Doterajší profil odloží. Do roly len
  pridáva, nič z nej neodoberie.

Citlivé zariadenie dostane len miestnosť. Hlas ho sám neovláda a do modulu ho dá len správca v profile. Čo človek odmietol alebo
hlasu vypol, to sa znova neponúka. Miestnosť, ktorú profil ešte nemá, hlas pozná hneď, moduly až po `bin/domov navrh-profilu`.

Keby integrácia udalosť zmeškala, pozrie sa na to stroj `mozog` aspoň každých 5 minút. Čo nemá integrácia na starosti (scény,
zoznamy úloh, entity bez čísla v registri), ponúkne sám. Zoznam má v `/var/lib/kardea/ponuka.json`.

Vypínač alebo tlačidlo, pri ktorom ani meno, ani svetlo na tom istom zariadení, ani profil nehovoria, čo ovláda, hlasu sám
neponúkne a raz sa naň opýta. Keď mu odpoviete, v `zariadenia` ho označíte ako `bezne` alebo mu dáte jasné meno, napríklad
„Lampa“, ponúkne ho. Neznámy vypínač, ktorý už v ponuke je, z nej nesťahuje, ale povie o ňom.

Rozhovor s asistentkou má mať na ovládanie vybraný len Assist. Iné rozhranie ponuku pre hlas obchádza, `bin/domov over
08-hlas` to povie ako chybu a rozhodnutie nechá na človeka.

### Meno asistentky

`"asistent": {"meno": "Iris", "vybrala_sama": false}`. Odtiaľto ide meno do odpovedí, správ, aplikácie, kartičky aj do zadania pre AI.
Ak pole chýba, dom použije platné staršie meno z `asistentka.meno`. Ak staršie meno chýba alebo nespĺňa pravidlá,
dom použije predvolené meno. Pôvodný profil sa pri čítaní nemení.

- Má 2 až 20 písmen latinky s diakritikou, najviac dve slová, a píše sa v prvom páde.
- Nesmie sa volať ako člen domácnosti (ani podobne, „Janu“ znie ako Jana), miestnosť, zariadenie alebo modul, ani použiť slovo
  z povelov alebo slovo, na ktoré počúva hlasová jednotka. Profil také meno odmietne a povie prečo. Vlastné `hej <meno>` nevadí.
- Keď si ho má asistentka vybrať sama, do poľa `meno` v návrhu napíšte „nech si vyberie sama“. Bez účtu AI si ho vyberie zo
  zoznamu, s účtom navrhne tri a jedno potvrdí správca.
- Hlasom: „Odteraz sa voláš Iris“ alebo „vyber si meno sama“. Kým zmenu nepotvrdí správca v telefóne, nič sa nezmení. Potvrdené
  meno zapíše do profilu stroj `mozog`, doterajší profil odloží. Kým ho nezapíše, ďalšiu zmenu dom neprijme. Z vety sa uberie len
  interpunkcia na konci; iné znaky meno odmietnu. Zariadením je aj vypnuté alebo nedostupné zariadenie z Home Assistanta.

Ak je nainštalovaná aplikácia pre telefóny, jej server sa po zmene znova spustí aj vtedy, keď nebežal.
Každý nový beh potvrdí načítané meno miestnou značkou v súkromnom adresári `/run/redimo-app`. Po troch neúspešných pokusoch
ostane žiadosť otvorená. Skontrolujte krok `15-aplikacia`. Dom potom čaká na potvrdenie bez ďalších reštartov.

**Meno nie je budiace slovo.** Jednotka počúva len na slová, pre ktoré má model. Dom to povie pri voľbe aj na otázku „ako sa voláš?“
a uvedie, na čo počúva teraz.

### Budiace slovo

Platí slovo, ktoré má hlasová jednotka zapnuté, napríklad `Okay Nabu`. Program ho na nej nemení, lebo vlastné „Hej Kardea“
zatiaľ nemáme. Iné z jej ponuky zapne človek v Home Assistante na stránke zariadenia. `asistentka.budiace_slovo` je slovo, ktoré
domácnosť chce: návrh profilu sa naň opýta s prvou jednotkou v dome a navrhne to, ktoré má jednotka zapnuté.

Kontrola (`bin/domov over 09-moduly`) jednou vetou povie, na čo každá jednotka počúva, čo ponúka a kde sa to mení. Iné slovo v
profile nie je chyba. Krok 09 si slová jednotiek zapamätá a doklad o odovzdaní uvedie tie. Veľké písmená, diakritika ani čiarky
nerozhodujú.

## Ostatné súbory

- `stroje.json`: každý stroj `{ "adresa": IPv4/IPv6/meno hostiteľa, "port": 1–65535 }`.
- `miestnosti.json`: `{ id, nazov, kde, kam, oblast_ha, satelit, reproduktor, hlasenia }`; `satelit`/`reproduktor` sú entity_id alebo `null`; id a `oblast_ha` bez duplicít.
- `roly.json`: rola `dom.nehlasit` je zoznam vecí, ktoré smú ostať otvorené alebo zapnuté a domácnosť o nich nechce
  počuť. Staršie `dohlad.nestrazit`, `odchod.nehlasit` a `rano_vecer.nevsimat` sa do nej pri čítaní zlúčia samy.
- `roly.json`: rola `tv.televizory` je zoznam televízorov pre všetky moduly, prvý je hlavný. Každý televízor je v nej raz, aj
  keď ho Home Assistant pozná z viacerých integrácií. Staršia `tv.televizor` sa na ňu pri čítaní prevedie sama.
- `roly.json`: `vzduch.ventilator_<miestnosť>` je ventilátor, ktorý odsáva vlhkosť, `vzduch.cisticky` zoznam čističiek vzduchu a
  nepovinná `vzduch.vlhkost_<miestnosť>` vlhkomery, podľa ktorých sa tam rozhoduje. Bez nej platia všetky v miestnosti.
- `roly.json`: kľúč v tvare `oblast.meno` (`^[a-z_]+(\.[a-z0-9_]+)+$`) → entity_id alebo neprázdny zoznam entity_id. Entity_id: `^[a-z][a-z0-9_]*\.[a-z0-9_]+$`.

- `moduly/<id>.json`: nepovinné vlastné údaje modulu, napríklad obľúbené stanice modulu `hudba`. Je to jeden JSON
  objekt, jeho polia opisuje `NAVOD.md` modulu a kontroluje ich modul. Návrh z Home Assistanta ich nemení. Upraviť sa dajú v
  návrhu, ktorý pripraví `bin/domov navrh-profilu --uprav`: prijatím sa priečinok `moduly` nahradí tým z návrhu.

Chýbajúci súbor, neznáme pole, duplicitné id a neplatná hodnota sú chyba –
nikdy nie tichá predvolená hodnota. Výnimkou sú nepovinné polia: `citlive`
má predvolené tie najopatrnejšie hodnoty a chýbajúce `miesta` znamenajú prázdny zoznam. Načítané objekty sú nemenné (frozen
dataclass, tuple, MappingProxyType).

## Čo navrhne program
Porovnanie odchodu s dverami a pohybom pri možnej návšteve povoľuje samostatný súhlas `navsteva`.

Modul `pritomnost` je vypnutý. Po súhlase domácnosti cez `bin/domov suhlas pritomnost ano` si každý člen sám vyberie svoj telefón.

Návrh prečíta Home Assistant a zapíše, čo v ňom spoznal. Človek ho pred prijatím smie zmeniť celý.

- **Nový dom sa ozve od prvého dňa.** Moduly `hlas`, `dohlad`, `rano_vecer`, `odchod`, `pamat`, `samokontrola`, `nakup`,
  `casovac`, `vzduch`, `otazky` sú zapnuté vždy, `prosba` až po súhlase, `svetla`, `kurenie`, `tv`, `budik` a `hudba` vtedy, keď dom má svetlo, termostat,
  televízor alebo reproduktor, `spotrebice` vtedy, keď sa našiel spotrebič alebo vysávač. Zapnutá je aj `siet`, spustí sa však až
  po súhlase.
- **Učenie z viet** ostáva vypnuté. Vyžaduje zapnutý modul aj súhlas `ucenie`. Otázky pri `bin/domov suhlas` rozlišujú
  miestne učenie a odovzdanie viet agentovi domácnosti (`ucenie_agent`).
- **Na vodu a súkromie sa pýta:** `zavlaha` a `kamery` ostanú vypnuté, kým človek nepovie áno. Zariadenia pre ne už v rolách sú.
  Spoločný kalendár vyberá tiež človek, lebo jeho udalosti zaznejú nahlas.
- **Roly, ktoré doplní sám:** svetlá, termostaty, vchod a televízory; telefóny ľudí s aplikáciou Home Assistant; predpoveď
  počasia a dažďový snímač; teplomer v mrazničke a chladničke podľa mena; svetlo na pohyb na chodbe, schodoch a v komore, kde nikto
  nesedí; svetlo pri vchode na príchod domov; reproduktor na budenie v každej izbe, kde sa spí, a stmievateľné svetlá v nej;
  práčka, sušička a umývačka podľa mena, zo stavu spotrebiča alebo z odberu zásuvky; vysávač a snímač jeho plného koša;
  ventilátor v kúpeľni a na WC a čističky vzduchu. Zásuvku alebo vypínač len vtedy, keď ich meno hovorí, čo je na nich.
- **Dom, ktorý už beží, sa nezmení.** Čo človek vypol, ostane vypnuté. Nové možnosti a moduly, pre ktoré sa našlo prvé zariadenie,
  sú v návrhu ako jedna otázka a platia, až keď ho človek prijme.

## Zmena platného profilu
Platný profil sa neupravuje naživo, každá zmena ide cez návrh v `/etc/kardea/domacnost-navrh` na stroji `mozog`:
- `bin/domov navrh-profilu` po pridaní izby alebo zariadenia. Keď v Home Assistante nič nepribudlo, návrh nenechá.
- `bin/domov navrh-profilu --uprav`, keď chce človek zmeniť čokoľvek iné. Návrh je kópia platného profilu.

`bin/domov over 06-domacnost` pri každej otvorenej otázke povie súbor a pole, kam odpoveď patrí. Návrh prijme
`bin/domov prijmi-profil`: overí ho, doterajší profil odloží do `/etc/kardea/domacnost-zalohy` a nový zapíše. Adresy strojov `ha`
a `mozog` porovnáva kontrola so skutočnými, po zmene ich krok 06 dá do návrhu sám.

## Osoby a členovia
Profil hovorí, ako sa kto volá, ako ho osloviť a podľa čoho dom zistí, či je doma. Podľa `rola` sa osoby zapíšu do domácnosti pri jej založení
(`domov-clenovia zaloz`, bez hostí, tí musia mať koniec). Odvtedy o právach rozhodujú podpísané listiny a mení ich správca vo formulároch
integrácie Redimo Domov, nie profil ([CLENOVIA.md](CLENOVIA.md)). Účet v Home Assistante si dom nájde podľa `pritomnost`, inak podľa mena osoby.
`citlive.potvrdzuju` platí ďalej, ale len pre toho, komu to dovoľuje aj členstvo.

## Použitie v kóde

```python
from kardea_domacnost import nacitaj, ChybaProfilu

d = nacitaj()                      # cesta z KARDEA_DOMACNOST alebo /etc/kardea/domacnost
d = nacitaj("/cesta/k/profilu")
d.osoba("jana").meno               # Osoba alebo None
d.vlastnici()                      # tuple vlastníkov
d.miestnost_podla_oblasti("vzor_obyvacka")
d.rola("termostat.hlavny")         # "climate.vzor_termostat_hlavny"
d.roly_zoznam("dvere.vchod")        # tuple všetkých entít
d.modul("hlas")                    # True; neznámy modul = ChybaProfilu
d.udaje("hudba")                   # údaje z moduly/hudba.json, len na čítanie; {} keď súbor nie je
d.miesto("domov").kde              # "doma"; None, keď miesto nie je
d.citlive_povolene("zamky")        # False; smie hlas požiadať? neznámy druh = ChybaProfilu
d.suhlas("pocasie")                # False; nový tok údajov alebo citlivá funkcia bez odpovede áno
d.brany_s_ochranou                 # tuple entít cover.…
d.zariadenia                       # entita → druh alebo "bezne", len na čítanie
d.potvrdzovatelia()                # vlastníci a osoby z citlive.potvrdzuju
d.teplota_hranice()                # (7, 26)
d.mraz                             # True, ochrana pred zamrznutím
d.adresa("ha")                     # "192.0.2.10"
d.url("ha", cesta="api")           # "http://192.0.2.10:80/api"
```

## Ako profil overiť

```bash
python3 -I jadro/kardea/bin/kardea_domacnost.py over domacnost-vzor
```

Návratový kód `0` = v poriadku, `1` = každá chyba vypísaná po riadku so súborom,
poľom, problémom a radou, čo s tým. Testy: `python3 -m pytest -q testy/test_kardea_domacnost.py`.
