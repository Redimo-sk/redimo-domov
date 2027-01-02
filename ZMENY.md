# Zmeny

Čo sa vo verzii zmení pre ľudí. Ako sa píšu, je v [docs/VYDAVANIE.md](docs/VYDAVANIE.md).

## 2026.12.13
Súhlas: žiadny

Redimo Domov je vývojová verzia. Čo je vyskúšané, hovorí README, časť V akom stave sú časti.

- Pribudlo veľa nových možností pre telefón, hlas a domácnosť. Tie, ktoré pracujú s údajmi ľudí, sú vypnuté, kým ich sami
  nezapnete. Čo už máte nastavené, ostane. Pozriete si ich po témach príkazom `bin/domov suhlasy`.
- Aplikácia domu má nové obrazovky: hudbu, televízor, kúrenie, svetlá, budík a hodiny. Dá sa zamknúť odtlačkom alebo tvárou,
  na spoločnom tablete vlastným PIN. Balík pre Android ešte nevydávame, čaká ho skúška na skutočnom telefóne. Fungovať bude
  len v domácej sieti.
- Zdieľanie polohy z telefónu je vypnuté, kým ho človek sám nezapne. Opravili sme pridanie telefónu pozvánkou a čas domu na
  obrazovke. Odstránené zariadenie z nej hneď zmizne. V nastaveniach nájdete kontakt na vývojára.
- Dom pozná režim pre film, vlastné scény, farbu a odtieň svetla hlasom, pomalé zhasínanie, hudbu vo viacerých izbách a tipy
  na filmy z knižnice, ktorú si pripojíte. Keď mu poviete, že máte hostí, súkromné veci nepovie nahlas.
- Na volanie o pomoc dom odpovie aj počas filmu a v tichom režime a poradí zavolať 112, sám nikomu nevolá. Pri úniku plynu
  upozorní a upozornenie opakuje, sám pri ňom nič nezapína ani nevypína.
- Kúrenie má strop, pri mraze a mlčiacich teplomeroch drží bezpečnú teplotu a o neodpovedajúcom kotle pošle naliehavú správu.
- Volanie o pomoc, strop kúrenia, film, scény a hudba vo viacerých izbách ešte neboli vyskúšané so skutočnými zariadeniami.
  Kúrenie a poplachy si najprv vyskúšajte u seba, až potom sa na ne spoliehajte.
- Dom sleduje batérie, časté výpadky, nezvyčajnú spotrebu a cez deň aj stav počítača, na ktorom beží. Po poplachu príde
  správa, čo sa skončilo a čo dom nevie potvrdiť. Všeobecne pomenované vypínače dostanú mená podľa miestnosti, vaše mená sa
  nemenia.
- Správca vidí limity pripojených služieb AI a dom pri ich vyčerpaní použije povolenú náhradu. Pribudli návody na zapojenia a
  na stavbu domu bez agenta, vypíše ich `bin/domov navod`. Celý dom podľa nich ešte nikto nepostavil.
- Známe obmedzenie: ak máte pripojený účet AI, heslá a čísla, ktoré asistentke poviete, sa môžu dostať k jeho poskytovateľovi.
  Dom ich zatiaľ neskrýva.


## 2026.12.12
Súhlas: žiadny

Redimo Domov je vývojová verzia. Čo je vyskúšané, hovorí README, časť V akom stave sú časti.

- Bezpečnejšie spojenie domov jednej rodiny: povel z iného domu v mene človeka dom prijme, len keď ten človek v oboch domoch
  svojím telefónom potvrdil, že sú jeho. Posielanie takých povelov ešte pripravujeme.
- Bezpečnejšia sieť domácností: dom vylúčený za zneužitie sa vráti len so súhlasom správcu siete. Pri strate alebo ukradnutí
  kľúča sa nič nemení.
- V bežnej prevádzke domu sa nič nemení.

## 2026.12.11
Súhlas: kanal: Chcete pripojiť domácnosť k podpore Redimo, prijímať odpovede a odosielať jednotlivo schválené správy?

Redimo Domov je vývojová verzia. Čo je vyskúšané, hovorí README, časť V akom stave sú časti.

- Spojenie s podporou Redimo funguje, len keď s ním výslovne súhlasíte. Bez súhlasu dom podpore nič nepošle. Súhlas môžete
  kedykoľvek odvolať a platí to hneď.
- Ak ste spojenie s podporou používali a na túto otázku ste ešte neodpovedali, aktualizácia ho pozastaví. Nič sa nezmaže a
  dom vám povie, ako ho znova zapnúť.
- Každú správu s obsahom schvaľujete osobitne, aj výsledok aktualizácie. Automatické odosielanie sme zrušili. Po súhlase chodia
  bez schválenia už len technické potvrdenia spojenia.
- Keď sa aktualizácia nepodarí, dom povie konkrétnejšie, čo ju zastavilo.
- Keď dom niečo naplánuje na neskôr, sľúbi len to, čo vie dodržať. Ak sa to nepodarí alebo výsledok nebude istý, pokúsi sa
  vám ozvať.
- Staršia verzia sa na tento súhlas nepýta. Ak vrátite len programy a spojenie pozastavila aktualizácia, pokúsi sa ho znova
  zapnúť. Vaše „nie“ pri tom ostane. Úplná obnova zo zálohy vráti nastavenie spojenia z času zálohy, aj keby ste ho
  medzitým odmietli.

## 2026.12.10
Súhlas: pamat_vyznam: Smie sa pamäť domu hľadať aj podľa významu, keď text zapamätaných viet a otázok aj s menami v nich odíde vášmu poskytovateľovi AI a ten si ho môže ponechať podľa svojich podmienok?

Redimo Domov je vývojová verzia. Čo je vyskúšané, hovorí README, časť V akom stave sú časti.

- Čo asistentke poviete na zapamätanie zo svojho telefónu, uvidíte v pamäti domu len vy. Správca to môže ešte asi desať dní
  nájsť v histórii Home Assistanta. Čo poviete v izbe, ostáva spoločné, rovnako ako vety spred tejto verzie.
- Pamäť vie hľadať aj podľa významu, nielen podľa slov. Zapne sa, len keď to dovolíte. Potom odíde k vášmu poskytovateľovi AI
  text viet vrátane osobných.
- Ak je váš dom v sieti domácností, zapamätá si, ako sa mu osvedčili riešenia iných domov. Ostatným to pošle, až keď si
  správca prečíta nové znenie súhlasu a potvrdí ho.
- Po odchode člena z domácnosti jeho osobné vety nikto neuvidí. V dome ostanú, kým ich správca počítača nezmaže.
- Ak vrátite staršiu verziu, osobné vety ostanú uložené, ale neuvidíte ich. Nové vety z telefónu budú v staršej verzii
  spoločné.

## 2026.12.9
Súhlas: žiadny

Redimo Domov je vývojová verzia. Čo je vyskúšané, hovorí README, časť V akom stave sú časti.

- V aplikácii domu pribudla stránka Merače. Prvý merač pridá správca, odpočty potom zapisuje každý dospelý člen vo svojom
  telefóne. Aplikácia si drží celú históriu.
- Omyl opravíte bez straty pôvodného údaja, svoj odpočet sami, cudzí správca. Pri výmene merača sa naraz uloží konečný stav
  starého aj začiatok nového.
- Deti, hostia ani spoločný tablet merače nevidia. Odpočty ostávajú v dome a sú v jeho zálohe. Nikam sa neposielajú.
- Vo výpise údajov domácnosti sú aj merače a odpočty, vo výpise jedného človeka len tie, ktoré zapísal.
- Známe obmedzenie: starší chýbajúci odpočet sa dodatočne doplniť nedá a pretočenie číselníka dom nerozpozná.
- Pri návrate na staršiu verziu sa stav domu dá prečítať aj počas výmeny programov.

## 2026.12.8
Súhlas: žiadny

Redimo Domov je vývojová verzia. Čo je vyskúšané, hovorí README, časť V akom stave sú časti.

- Asistentku môžete premenovať, napríklad „Odteraz sa voláš Iris“, alebo si meno vyberie
  sama. Zmenu potvrdí správca v telefóne. Hlasová jednotka ďalej počúva len na svoje budiace slovo, na nové meno nie.
- S účtom AI môžete povel odložiť najviac o 24 hodín, napríklad „o dvadsať minút zhasni v kuchyni“. Keď sa nepodarí alebo sa
  jeho výsledok nepotvrdí, dom to povie v izbe alebo pošle do telefónu. Keď sa podarí, neozve sa.
- Zámky, brány, alarm, vodu ani ohrev odložiť nejde. Tie sa ovládajú len hneď.
- Po reštarte dom odložené povely nevykoná, len povie, ktoré neurobil.
- Známe obmedzenie: pri hudbe a niektorých iných poveloch dom nevie overiť výsledok. Aj keď sa odložený povel vykoná,
  povie, že výsledok nepotvrdil.
- Ak skôr nastavené meno asistentky nespĺňa pravidlá pre mená, dom bude používať predvolené meno. Uložené nastavenie neprepíše.
- Keď po premenovaní vrátite staršiu verziu a necháte si dnešné údaje, nové meno ostane.

## 2026.12.7
Súhlas: žiadny

Redimo Domov je vývojová verzia. Čo je vyskúšané, hovorí README, časť V akom stave sú časti.

- Ak váš dom už má doklad o odovzdaní, po aktualizácii aj po návrate dostane správne číslo verzie, aj keď ešte niečo
  čaká na vás, napríklad odobratie prístupu agentovi.
- Keď čaká už len odovzdanie, správa po aktualizácii to povie. Pri prvom prechode zo staršej verzie ho ešte môže uviesť
  medzi vecami, ktoré nefungovali už predtým. Skutočný stav ukáže `bin/domov over 13-odovzdanie`.
- Ostatné domy vašej skupiny sa vtedy o konci údržby dozvedia hneď, nie až asi po hodine.

## 2026.12.6
Súhlas: žiadny

Redimo Domov je vývojová verzia. Čo je vyskúšané, hovorí README, časť V akom stave sú časti.

- Dom, ktorý odhlásite zo siete domácností, sa to dozvie od ktoréhokoľvek iného domu. Nepotrebuje na to centrálu
  a dozvie sa to aj vtedy, keď bol počas odhlásenia vypnutý.
- Po odchode už dom sieti nič neposiela, ostatné v ňom ide ďalej a ľuďom ostanú ich práva.
- Znova ho pripojíte príkazom `bin/domov siet pripoj`, ktorý pripraví nové kľúče, a potom
  `bin/domov siet preukaz <výzva>`. Keď sa pripojenie preruší, príkaz zopakujte.
- Text, ktorý ste schválili pre ostatné domácnosti, ostane u vás, kým ho neprevezme aspoň jeden iný dom.
- Známe obmedzenie: po obnove staršej zálohy môže odhlásený dom chvíľu komunikovať so susedom, ktorý o odhlásení
  ešte nevie. Skončí to, keď sa spojí s domom, ktorý o ňom vie.
- Do siete domácností sa zatiaľ vstupuje len na pozvánku.

## 2026.12.5
Súhlas: žiadny

Redimo Domov je vývojová verzia. Čo je vyskúšané, hovorí README, časť V akom stave sú časti.

- Cez `bin/domov podpora opytaj` pripravíte otázku pre podporu a pred odoslaním ju schválite v termináli.
  Odpovede si prečítate cez `bin/domov podpora` a ďalšiu správu pridáte cez `bin/domov podpora dopln <číslo>`.
- Otázka odíde, až keď je domácnosť pripojená k podpore. Kanál je predvolene vypnutý a prvé domácnosti pripája
  Redimo ručne. Postup je v [docs/KANAL.md](docs/KANAL.md).
- Po 30 dňoch bez správy vás dom upozorní, že podpora dostane doplnenie ako novú otázku, pričom doma zostane
  číslo rozhovoru aj staršie odpovede.
- Keď sa preruší spojenie cez relé, dom ho skúša obnoviť sám.
- Samokontrola rozlíši, čo naozaj overila, čo je pokazené a čo iba čaká na kontrolu.
- Pribudol návod na výber servera s dvomi zostavami a návod na samostatný dom, ktorý nie je v domácej skupine.

## 2026.12.3
Súhlas: žiadny

**Bezpečnostné vydanie, opravuje chybu hlasového ovládania.** Ak máte hlasovú jednotku a verziu 2026.12.1 alebo 2026.12.2, nainštalujte ho čo najskôr. Pri voľbe Všetky alebo Len bezpečnostné ho dom nainštaluje sám. Pri voľbe Žiadne, alebo ak ste si ešte nevybrali, ho nainštalujte podľa návodu, časť Aktualizácie. Redimo Domov je vývojová verzia, v skutočnej domácnosti sme ju ešte neskúšali.

- Hlasová jednotka počúva už len po oslovení, aj keď sa asistentka na niečo opýta. Pred každou odpoveďou ju preto oslovte. Predtým sa veta z televízora mohla stať povelom, napríklad zhasnúť svetlá.
- Voľba „Po odpovedi počúvať ďalej“ na stránke Domov zmizne, nič netreba nastavovať.
- Keď vám asistentka nerozumie, povie to a požiada, aby ste ju oslovili znova.
- Rozhovor bez oslovovania vrátime v niektorej z ďalších verzií, termín zatiaľ nepoznáme.

## 2026.12.2
Súhlas: žiadny

**Bezpečnostné vydanie, pre chybu súkromia zatiaľ vypína upozornenia na osobu vonku a posielanie snímok z kamier.** Ak máte verziu 2026.12.1 a používate kamery, nainštalujte toto vydanie čo najskôr. Pri voľbe Všetky alebo Len bezpečnostné ho dom nainštaluje sám. Pri voľbe Žiadne, alebo ak ste si ešte nevybrali, ho nainštalujte podľa [návodu](https://github.com/Redimo-sk/redimo-domov/blob/main/docs/NAVOD-CLOVEK.md), časť Aktualizácie. Redimo Domov je vývojová verzia, v skutočnej domácnosti sme ju ešte neskúšali.

- Upozornenia na osobu vonku sú zatiaľ vypnuté pre všetkých vrátane správcu. Nepríde správa ani snímka, nič nezaznie nahlas a na otázku, či bol niekto vonku, dom neodpovie. Nespoliehajte sa preto na ne a povedzte to aj ostatným v domácnosti.
- Dôvod: vo verzii 2026.12.1 dostal snímku každý dospelý, aj ten, komu správca právo na kamery vypol, a správu bez obrázka aj dieťa a hosť. Kým toto vydanie nenainštalujete, platí to ďalej.
- Pri samočinnej aktualizácii sa upozornenia vypnú aj bez vášho zásahu, nič netreba nastavovať.
- Obraz z kamier si ďalej pozriete v Home Assistante. Vidí ho tam každý, kto v ňom má účet.
- Ostáva jediné hlásenie, o poruche kamery, nie o ľuďoch: keď niektorá kamera vyše hodiny nedáva obraz, dom to napíše do všetkých telefónov bez jej názvu a miesta. Ktorá to je, uvidí správca v Home Assistante.
- Upozornenia vrátime v niektorej z ďalších verzií, termín zatiaľ nepoznáme.
- Snímky, ktoré už prišli do telefónov, vydanie nevymaže.
- Známe obmedzenie: ak ste telefóny zadali agentovi ručne a dva majú rovnaký názov, dom ich môže zameniť. Minútka spustená v telefóne alebo predstavenie nového člena potom príde inému človeku. Opravu pripravujeme do niektorej z ďalších verzií.
- Ak sa vás to týka, dajte každému telefónu iný názov. V telefóne v aplikácii Home Assistant otvorte jej nastavenia a zmeňte názov zariadenia, potom Home Assistant reštartujte. Nový názov povedzte agentovi.

**Známa chyba hlasového ovládania.** Keď sa vás asistentka na niečo opýta, hlasová jednotka počúva odpoveď bez oslovenia aj vtedy, keď v izbe hrá televízor alebo hudba. Veta z filmu sa tak môže stať povelom, napríklad zhasnúť svetlá, zmeniť teplotu alebo zapnúť režim Odchádzame, ktorý zhasne svetlá, zastaví hudbu a zníži kúrenie.

Týka sa to domácností s hlasovou jednotkou a verziou 2026.12.1 alebo 2026.12.2.

**Čo urobiť hneď:** oslovte asistentku a povedzte „Nepočúvaj bez oslovenia.“ Rovnaký účinok má nastavenie „Po odpovedi počúvať ďalej“ na stránke Domov v Home Assistante, zvoľte „nikdy“. Jednotka potom bez oslovenia nepočúva a pred každou odpoveďou ju treba osloviť.

Odomknutie dverí, otvorenie brány, vypnutie alarmu a zapnutie ohrevu, napríklad bojlera, vždy čakajú na potvrdenie v telefóne alebo tlačidlom, ktoré na to určil správca. Ak príde žiadosť, ktorú ste nevyslovili, nepotvrdzujte ju a dom ju nevykoná.

Ak správca v nastavení domácnosti povolil hlasové povely pre zámky, alarm, brány, vodu alebo ohrev, veta z filmu môže bez potvrdenia zamknúť dvere, zapnúť alarm, zatvoriť vodu, plyn alebo bránu a vypnúť ohrev. Skontrolujte ich preto, keď sa asistentka opýtala pri zapnutom televízore. Na začiatku tieto povely povolené nie sú. Ak si nie ste istí, opýtajte sa správcu.

Opravuje to verzia 2026.12.3, nájdete ju tu medzi vydaniami.

S otázkami sa ozvite cez https://redimo.sk/kontakt/.

## 2026.12.1
Súhlas: aktualizacie: Dom sa raz za hodinu pozrie na GitHub, či vyšlo nové podpísané vydanie. GitHub pritom uvidí internetovú adresu domácnosti. Ktoré aktualizácie chcete dostávať – všetky, len bezpečnostné alebo žiadne?

Prvé podpísané vydanie. Je to vývojová verzia. Skúšali sme ju na virtuálnom počítači, v skutočnej domácnosti ešte nie. **Pozor: inštalácia vymaže celý disk počítača. Použite samostatný počítač, na ktorom nič nepotrebujete.**

- Dom sa vie aktualizovať sám. Pri inštalácii si vyberiete všetky aktualizácie, len bezpečnostné alebo žiadne. Kým si nevyberiete, dom nič nehľadá ani neinštaluje. Podrobnosti sú v návode, v časti Aktualizácie.
- Opravy inštalácie, návratu na predošlú verziu, domácej skupiny a dokladu o odovzdaní.

Pred inštaláciou aj pred návratom na predošlú verziu si prečítajte návod.

## 0.1.0
Súhlas: rozhovor_dnes: Smie dom k vašej otázke pridať pre AI krátky súhrn dňa: počasie, spoločný kalendár, čo je otvorené, kto je doma a čo si k nej pamätá?; samokontrola: Má dom každých päť minút skúšať, či hlas funguje, a čo sa zasekne, sám reštartovať?; prirodzeny_hlas: Má dom hovoriť prirodzenejším hlasom cez váš účet Google alebo Mistral, ak ho máte, hoci tam odíde text odpovedí a hlásení a platí sa podľa jeho cenníka?; prepis_uctom: Váš účet AI rozumie hlasovým povelom spoľahlivejšie než dom. Zvuk každého povelu aj to, čo jednotka začuje, keď po odpovedi ešte počúva, však potom odíde k jeho poskytovateľovi. Bez súhlasu ostáva zvuk doma. Smie ich prepisovať?
- Nový dom sa ozve od prvého dňa. Bez nastavovania stráži vodu, dym, mrazničku a otvorené dvere, píše do telefónov, ráno povie
  prehľad, večer pripomenie zajtrajšok, len keď zajtra niečo je, a s reproduktorom aj budí. Dom, ktorý už beží, ostáva, ako bol.
- Pripomienky sa opakujú: odpad večer vopred, narodeniny ráno, sezónne práce podľa výberu na stránke Domov. Budík na pracovné dni
  pozná sviatky aj voľno z kalendára a v izbe zvoní viacerým: „Zobuď Petra o šiestej.“ Kde už zvonil, zvoní cez sviatky ďalej, kým
  nepoviete „cez sviatky ma nebuď“.
- Na „mám si vziať dáždnik?“ alebo „čo ma dnes čaká?“ odpovie asistentka hneď, keď dovolíte, aby AI dostala krátky súhrn dňa.
  Keď sa opýta ona, hlasová jednotka počúva ďalej a netreba ju znova osloviť. Rozhovor skončíte slovom „ticho“ alebo „nič“.
- Keď uprostred nočnej zálohy vypadne prúd, dom sa po zapnutí počítača rozbehne sám. Predtým časť domu ostala zamknutá.
- Po aktualizácii si dom sám vyskúša, či rozumie vetám, ktorým rozumel predtým. Keď niektorej nerozumie, vráti sa na predošlú verziu.
- Dom každých päť minút skúša, či mu rozumiete a či vie odpovedať. Čo sa zasekne, reštartuje, a keď to nepomôže, napíše vám, čo
  nejde a čo ide ďalej. Bez internetu vás hlasové jednotky počúvajú ďalej, reč vtedy prepisuje dom sám.
- Na stránke Domov vidíte odhad, koľko stojí AI. Môžete jej určiť mesačnú sumu: po minutí voľný rozhovor do konca mesiaca stojí,
  povely idú ďalej.
- Asistentka vedie nákupný zoznam: „Pridaj mlieko na nákup“, „čo mám kúpiť“. Je aj na stránke Domov. Minútka sa ozve tam, kde ste
  ju spustili, a prežije aj reštart domu.
- Dom raz povie, že práčka, sušička alebo umývačka skončila, v noci až ráno. Vysávač poslúchne „povysávaj“ a „vysávač domov“ a na
  otázku povie, prečo dnes neupratal. Keď to zapnete, upratuje, kým nikto nie je doma.
- Aj bez účtu AI a bez internetu dom odpovie na bežné otázky: „aká je vonku teplota?“, „je zatvorené okno v spálni?“, „bude zajtra
  pršať?“, „čo máme dnes v kalendári?“, „kto má dnes meniny?“, „kto je doma?“, „čo vieš?“. Čo nemá čím zistiť, to prizná. V dome,
  ktorý už beží, sa na ne raz opýta.
- Na „aký je tu vzduch?“ dom odpovie z merania. Ventilátor v kúpeľni zapne pri vlhku a sám ho vypne, čističku na noc stíši a raz
  za deň pripomenie vyvetranie. Čo prepnete vy, dve hodiny nemení.
- Na „čo je v neporiadku?“, „čo si dnes robila?“ a „prečo si zhasla?“ dom odpovie, aj čo urobil sám. Keď na noc ostane otvorené
  okno, vchod alebo garáž, raz vám to napíše; v dome, ktorý už beží, si to zapnite na stránke Domov.
- Asistentka vie hovoriť prirodzenejším hlasom cez váš účet Google alebo Mistral. Zapne sa, až keď to dovolíte a vyberiete si jeden
  z troch hlasov. Keď sa do dvoch sekúnd neozve alebo nejde internet, tú istú vetu povie miestny hlas. Google môže byť aj účtom na
  rozhovor a prepis reči.
