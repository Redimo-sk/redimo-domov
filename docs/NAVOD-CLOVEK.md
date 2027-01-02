# Návod pre vás

**Vývojová verzia.** Inštalácia na počítač s pripraveným Proxmoxom prešla na virtuálnom počítači aj na skutočnom mieste mimo nášho
servera. Vo vašej domácnosti ju treba nastaviť podľa vašich zariadení a zvykov.
Použite samostatný počítač, na ktorom nič nepotrebujete: hneď na začiatku sa vymaže celý jeho disk. Zámky, kúrenie a poplachy si
najprv vyskúšajte u seba, až potom sa na ne spoliehajte.

Dom postavíte dvoma rovnocennými cestami, ktoré vedú k rovnakému domu: sami podľa [NAVOD-SAM.md](NAVOD-SAM.md), kde je aj to, čo
tu robí agent, alebo s agentom podľa tohto návodu. Poradie prác, čas a kontrolu každej časti a tabuľku všetkých modulov a integrácií
má [POSTAVTE-SI-DOM.md](POSTAVTE-SI-DOM.md).

S agentom urobí väčšinu práce on. Je to program s umelou inteligenciou, napríklad Claude Code alebo Codex. Vy pripravíte počítač,
zadáte heslá a poviete, ako u vás doma žijete. Návody k zariadeniam, účtom a službám sú v [integracie/README.md](integracie/README.md).

**K čomu zatiaľ nemáme podrobný záznam skúšky:** skutočné zariadenia, potvrdzovanie na skutočnom telefóne, rozpoznávanie reči na bežnom počítači, prácu
skutočného agenta AI v domácnosti a obnovu celého domu na inom počítači. Do siete domácností sa zatiaľ vstupuje len na pozvánku a
domáca skupina ešte nebeží. Vlastná aplikácia má hotové obrazovky, telefón sa k nej zatiaľ nepripojí. Portál ešte len pripravujeme.

## 1. Pripravte počítač
- Vyberte počítač podľa [POZIADAVKY.md](POZIADAVKY.md) a pripojte ho káblom k routeru.
- **Všetko, čo je na jeho disku, sa zmaže.** Čo potrebujete, si najprv odložte inam. Disky, ktoré nechcete zmazať,
  z počítača radšej odpojte.
- Hneď po zapnutí počítača otvorte jeho nastavenie, zvyčajne klávesom Delete, F2, F10 alebo Esc. Nájdite voľbu
  Intel VT-x, AMD-V alebo SVM, zapnite ju (Enabled) a zmenu uložte. Bez nej virtuálne stroje nepobežia.

## 2. Nainštalujte Proxmox VE
Proxmox VE je bezplatný systém, v ktorom pobežia tri oddelené stroje vašej domácnosti.
1. Na inom počítači si z proxmox.com stiahnite Proxmox VE 9, súbor s koncovkou `.iso`. V programe balenaEtcher
   vyberte tento súbor a USB kľúč a spustite zápis. Obyčajné skopírovanie súboru nestačí.
2. Zapnite z USB kľúča pripravený počítač a zvoľte inštaláciu.
3. Vyberte disk, krajinu a časové pásmo. Pri disku skontrolujte veľkosť a názov, celý sa prepíše. Zadajte heslo
   správcu a svoj e-mail. Heslo si uložte.
4. Pri sieti zadajte názov `redimo-domov.home.arpa` a nechajte ponúknutú adresu. Zapíšte si ju a v routeri ju
   počítaču rezervujte, aby ju nedostalo iné zariadenie.
5. Po reštarte vyberte USB kľúč. Na inom počítači v prehliadači otvorte `https://ADRESA:8006`, napríklad
   `https://192.0.2.50:8006`, len s číslami, ktoré ste si zapísali. Prehliadač upozorní na certifikát. Je to
   v poriadku, lebo ho počítač vydal sám sebe. Prihláste sa menom `root`, to je účet správcu.

## 3. Pripravte si účty
Pozrite si tabuľku účtov v [POZIADAVKY.md](POZIADAVKY.md). Nemusíte mať všetky, doplniť ich môžete neskôr. Na voľný rozhovor s
asistentkou treba kľúč API od poskytovateľa AI, samotné predplatné Claude alebo ChatGPT naň nestačí.

## 4. Odovzdajte prácu agentovi
1. Na svojom notebooku otvorte agenta a prihláste sa v ňom. Súbory mu dávať nemusíte, stiahne si ich sám z
   `github.com/Redimo-sk/redimo-domov`.
2. Skopírujte mu text z [PROMPT.md](../PROMPT.md) a doplňte adresu z kroku 2.
3. Raz vás požiada, aby ste v okne terminálu, vo Windows je to PowerShell, spustili príkaz, ktorým mu dovolíte pripojiť sa. Heslo
   správcu Proxmoxu pri ňom zadáte vy.
4. Potom sa bude pýtať na ľudí, izby a zariadenia. Keď niečo neviete, povedzte to. Väčšina sa dá doplniť aj neskôr.
5. Opýta sa vás aj, kam sa má domácnosť zálohovať. Keď iný disk nemáte, môžete zálohu odložiť. Kým ju nezapnete, pri poruche disku
   prídete o nastavenie domu, jeho pamäť aj heslá.

### Heslá a kódy zadávate vy
Do rozhovoru s agentom ich nepíšte. Patria do konzoly, čo je okno s textom priamo v Proxmoxe:
1. Vľavo vyberte stroj `redimo-domov-mozog` a otvorte záložku Console. Prihlasovať sa tam netreba.
2. Napíšte príkaz, ktorý vám agent povie, a stlačte Enter.
3. Skopírovanú hodnotu vložte klávesmi Ctrl+Shift+V, na Macu Cmd+V, alebo pravým tlačidlom myši. Na obrazovke sa neukáže nič, to
   je v poriadku. Stlačte Enter a na ďalšiu výzvu ju vložte ešte raz.

Pri inštalácii vám konzola ukáže aj dva **obnovovacie kódy**, trezora a domácnosti. Nie sú rovnaké a nemá ich nikto okrem vás.
Každý si odpíšte, kým ho vidíte, a odložte mimo domu. Konzola potom chce jeho poslednú skupinu znakov, aby bolo isté, že ho máte.

## Hlasová jednotka v izbe
Jednotka je mikrofón s reproduktorom, napríklad Home Assistant Voice Preview Edition. Nie je povinná, povely sa dajú
písať aj hovoriť v aplikácii Home Assistant.

**Ako ju pridať.** Zapojte ju do nabíjačky a v Home Assistante ju pridajte podľa jeho pokynov. Potom ju zaraďte do
izby (oblasti), v ktorej stojí, a povedzte to agentovi. Asistentku a citlivosť nastaví dom sám, vaše vlastné voľby
nechá. Keď agent navrhne doplniť profil, potvrďte ho, aby dom v izbe aj hlásil.

**Kam ju dať.**
- Nie vedľa televízora, rádia ani iného reproduktora. Prekričia vás a môžu jednotku zobudiť.
- Na stôl alebo policu, asi vo výške medzi pásom a hlavou sediaceho človeka. Nie k zemi, do skrinky ani za záves.
- Od miesta, odkiaľ na ňu zvyčajne hovoríte, najviac tri až štyri metre a bez prekážky medzi vami.

**Keď nepočuje.**
1. Pozrite, či má prúd a či mikrofón nie je vypnutý prepínačom na jednotke.
2. Povedzte budiace slovo, ktoré má práve zapnuté. Je v doklade o odovzdaní a povie vám ho aj agent. Iné z jej ponuky zapnete v
   Home Assistante na stránke jednotky.
3. Skúste to zblízka. Ak zblízka počuje, presuňte ju bližšie k sebe alebo ďalej od zdroja hluku.
4. Odpojte ju na chvíľu od napájania a znova zapojte.
5. Ak stále nič, povedzte agentovi. Keď budete chcieť, prehrá na nej skúšobný zvuk. Bez vášho súhlasu ho neprehrá.

## Čo vie dom aj bez účtu AI
Na bežné otázky a povely odpovie dom sám, aj keď nejde internet. Hlasom vtedy rozumie menej presne.
Vyskúšali sme to v Home Assistante s vymyslenými zariadeniami. Napríklad:
- „Koľko je hodín?“ „Kto má dnes meniny?“ „Aká je teplota v obývačke?“ „Je niekde otvorené okno?“ „Kto je doma?“
- „Zhasni v kuchyni.“ „Rozsvieť v spálni na päťdesiat percent.“ „Vypni všetko.“ Vypne svetlá, televízor a hudbu, nič iné.
- „Pripomeň mi zajtra o ôsmej zavolať mame.“ „Daj minútku na päť minút.“ „Zopakuj to.“

**Meno asistentky** si zvolíte pri inštalácii alebo neskôr hlasom: „Odteraz sa voláš Iris.“ Môže si ho aj vybrať: „Vyber si meno
sama.“ Zmenu potvrdí správca v telefóne a trvá niekoľko minút. Hlasovú jednotku však ďalej oslovujete jej budiacim slovom, na nové meno
nepočúva. Na čo počúva, vám povie na „Ako sa voláš?“.

Čo dom nemá čím zistiť, to povie, napríklad keď v izbe nie je teplomer. Predpoveď počasia je z internetu. Kto je doma a čo je
v spoločnom kalendári, povie každému, kto sa opýta, aj návšteve. Ďalšie príklady vám dá na otázku „Čo vieš?“ Na voľný rozhovor treba účet AI.

**Pred každou odpoveďou hlasovú jednotku oslovte znova,** aj keď sa vás dom niečo opýta. Počúvanie bez oslovenia je v tejto
verzii vypnuté, aby sa veta z televízora alebo hudby nestala povelom. Vráti sa v niektorej z ďalších verzií, keď bude bezpečne
fungovať iba v tichej izbe.

**Keď si účet AI pripojíte,** jeho poskytovateľ dostane vety, ktorým dom sám nerozumie, a celý ten rozhovor. K tomu názov domácnosti,
oslovenia ľudí a názvy zariadení s miestnosťami. Stav zariadenia alebo zapamätanú vetu dostane, len keď ich AI potrebuje na odpoveď.
Ak pripojíte viac účtov, pri výpadku dostane ten istý rozhovor aj ďalší poskytovateľ. Mesačný strop je spoločný.
Poskytovateľ údaje spracúva podľa svojich podmienok a používanie si zvyčajne účtuje podľa spotreby. Všetko vymenúva [UDAJE.md](UDAJE.md).

**Zvuk povelov ostáva doma.** Prepisuje ho dom a pomýli si asi každé desiate slovo. Na konci inštalácie alebo po aktualizácii sa vás
opýta, či smie povely prepisovať váš účet AI. Ten im rozumie spoľahlivejšie. K poskytovateľovi potom odíde zvuk každého povelu.
Kým neodpoviete, platí nie. S účtom Anthropic prepisuje vždy dom, lebo ten prepis reči nemá.

Rozhodnutie zmeníte kedykoľvek. V Proxmoxe vyberte svoj počítač, potom Shell, a napíšte `cd /opt/redimo-domov`. Prepis cez účet
povolíte príkazom `bin/domov suhlas prepis_uctom ano`, vypnete ho príkazom `bin/domov suhlas prepis_uctom nie`.

## Nové zariadenie
Zariadenie pridajte v Home Assistante podľa jeho pokynov. Ostatné urobí dom, agenta ani novú verziu na to netreba:
1. Do piatich minút vám aplikácia Home Assistant v telefóne ukáže otázku, napríklad „Pribudlo: svetlo Lampa. V ktorej miestnosti
   je?“ Ťuknite na miestnosť. Keď ju medzi tlačidlami nevidíte, zvoľte Iná miestnosť a napíšte ju.
2. Odpovedať môžete aj hlasom: „Nové svetlo je v kuchyni.“ Všetky miestnosti naraz sú v Home Assistante: Nastavenia, Systém,
   Opravy.
3. Hlas ho pozná hneď a do minúty aj moduly. Pri snímači pohybu sa dom ešte opýta, či má rozsvecovať svetlo.

Keď pribudne veľa zariadení naraz, je to jedna otázka. Keď niektoré používať nechcete, zvoľte Nepoužívať alebo povedzte „nové
zariadenie nepoužívaj“, dom sa naň už nespýta. Zámok, bránu, alarm, kameru, uzáver a ohrev hlas sám neovládne ani po odpovedi, o
čo smie požiadať, určí správca v profile domácnosti. Dvere a alarm si vyskúšajte so svojím telefónom.

## Noc začína, keď zaspíte
Čas, od ktorého dom večer zhasína, stišuje alebo uberá z tepla, znamená „najskôr od“. Kým pozeráte film, chodíte po dome alebo sa
s ním rozprávate, nič sám nezmení a dokončí to, až keď dom utíchne.
- „Dobrú noc“ znamená, že sa už spí a čakať netreba. „Som hore“ alebo „nechaj svietiť“ ho zdrží ďalšie tri hodiny.
- V izbe bez snímača pohybu dom nevie, či v nej niekto potichu nečíta. Pred zhasnutím sa preto raz
  spýta správou v aplikácii Home Assistant v telefóne.
- Keď niektorý snímač pohybu neodpovedá, dom nevie, či ešte niekto nespí. Raz za noc sa preto spýta a utíchne, až keď sa štvrť
  hodiny nikto neozve. Cez deň vtedy neuberá nič, kým nie je isté, že ste všetci odišli.
- Čo si sami vypýtate, platí presne: „Vypni televízor o hodinu“ na nič nečaká. Ani mráz, strop teploty a voda nie.

## Slová
| Slovo | Čo znamená |
|---|---|
| domácnosť | ľudia, izby a zariadenia |
| dom | domácnosť aj s počítačom, na ktorom beží; byt a chata sú dva domy |
| domáca skupina | vaše vlastné domy, ktoré o sebe vedia a pomáhajú si |
| sieť domácností | anonymná spolupráca s cudzími domácnosťami |
| uzol | váš počítač v sieti domácností; ostatní z neho vidia len kód |
| trezor | miesto v počítači, kde sú zamknuté heslá a kľúče domácnosti |
| obnovovací kód trezora | otvorí trezor, keď sa kľúč k nemu stratí s počítačom |
| obnovovací kód domácnosti | vráti prístup správcovi, keď príde o telefón alebo o počítač |

## Rodina a domy
Koho správca do domácnosti pridá, ten je jej **člen**. Každý má jednu úlohu:

| Úloha | Čo smie |
|---|---|
| správca | všetko: nastavenie, ľudí aj zariadenia; aspoň jeden musí byť vždy |
| dospelý | ovláda celý dom, aj kúrenie, kamery a zámky; nastavenie a ľudí nemení |
| dieťa | ovláda len svoje izby a svoj budík; zámky, kúrenie a kamery nikdy |
| hosť | len sa pozerá, kamery nevidí; má určený koniec, potom ho dom sám odhlási |
| technik | dočasne vidí stav domu, ale nie ľudí ani kamery |

**Pridať člena** alebo zmeniť jeho úlohu vie len správca:
1. V Home Assistante otvorte Nastavenia, Ľudia, založte človeka a dovoľte mu prihlásiť sa. Nech sa prihlási v aplikácii Home
   Assistant vo svojom telefóne.
2. Otvorte Nastavenia, Zariadenia a služby, **Redimo Domov**, Nastaviť, Členovia. Zvoľte Pridať nového člena, alebo človeka zo
   zoznamu, a jeho úlohu. Dieťaťu vyberte aj miestnosti, hosťovi a technikovi, dokedy úloha platí.
3. Do piatich minút to potvrďte vo svojom telefóne. Dovtedy sa nezmení nič.

Prvý telefón, na ktorom niečo potvrdíte, si dom zapamätá. **Nepotvrdzujte preto na spoločnom tablete.** Tablet na stene prihláste
vlastným účtom a pridajte ho ako dieťa so všetkými izbami. Svetlá z neho zapnete, dvere neodomkne nikto. Koho odoberiete alebo
pozastavíte, toho dom hneď všade odhlási.

**Stratený telefón.** Správca otvorí Členovia, človeka a Zabudnúť jeho telefón. Dom ho všade odhlási a zapamätá si nový. Tomu, kto
domácnosť založil, pomôže len obnovovací kód domácnosti: v konzole stroja `redimo-domov-mozog` zadá `domov-clenovia obnov`, starý
kód prepíše a nový si odloží. Pri krádeži si zmeňte aj heslo do Home Assistanta.

**Správca navyše.** Keď Opravy v Home Assistante napíšu, že niekto je v ňom správcom navyše, vypnite jeho účtu voľbu Správca. Inak
obíde všetko, čo mu dom nedovoľuje.

**Dva vlastné domy,** napríklad byt a chatu, spojí domáca skupina. V tejto verzii ešte nejde, čaká na sieť domácností. Potom ju v
jednom dome založíte v časti Redimo Domov, Nastaviť, Domáca skupina, a zvolíte Pridať ďalší dom. Kód, ktorý uvidíte, zadáte do
desiatich minút v druhom dome na tom istom mieste. V oboch domoch vám do telefónu príde žiadosť s kontrolným číslom. Keď je
rovnaké, obe potvrďte.

**Čo o sebe domy vedia:** stav domu a zariadení, poplachy, kto je doma, kedy kamera niečo zachytila, merania, poruchy a ich opravy,
rutiny, automatizácie, nastavenia, zálohy a čo si dom zapamätal, ak sa to netýka konkrétneho človeka. Každú položku môžete vypnúť.
Heslá, kľúče a obraz z kamier si nevymieňajú nikdy. Budíky, kalendár a čo dom vie o vás si zatiaľ nevymieňajú tiež.

**Keď jeden dom stíchne,** ostatné to po piatich minútach napíšu jeho správcom aj s tým, čo o ňom vedeli naposledy. Keď sú domy len dva, správa
príde správcom toho druhého a prizná, že chyba môže byť aj v jeho internete. Fungujú pritom ďalej. Keď sa vráti, dostane všetko, čo zmeškal.

**Prepínanie.** V aplikácii Home Assistant otvorte jej nastavenia (Companion App), pridajte ďalší server a prihláste sa účtom,
ktorý v tom dome máte. K domu sa telefón dostane z jeho Wi-Fi. Odinakiaľ len vtedy, keď si v Home Assistante nastavíte prístup z
internetu, Redimo Domov ho nenastavuje.

## Sieť domácností
Domácnosti sa v nej delia o skúsenosti a osvedčené riešenia. Vaša v nej vystupuje len pod kódom, nie pod menom. **Zatiaľ sa do nej
vstupuje len na pozvánku** a požiadať o ňu sa ešte nedá. Účet Redimo ID ani sieť na bežné používanie nepotrebujete. Kým sa
nepripojíte, do siete nič neodchádza. Keď vstup otvoríme pre všetkých, napíšeme to sem.

**Ako je na tom dnes:** dva naše skúšobné domy si v nej 25. 12. 2026 vymenili správy, aj keď bol jej hlavný server vypnutý.
Prepojovací server, cez ktorý sa domy nájdu, je zatiaľ len jeden. Keď vypadne, schválené texty počkajú u vás.

Čo platí po pripojení, ukáže vám dom vopred celé a bez vášho súhlasu sa nespustí:

- **Texty odídu, len keď ich schválite.** Otázku, odpoveď, skúsenosť, riešenie aj hodnotenie pripraví agent. Vy uvidíte presné
  znenie a odíde, až keď napíšete áno.
- **Samo odchádza**, až keď sieť zapnete, len to, čo potrebuje, bez vášho textu: kód vášho domu s jeho preukazom do siete a
  potvrdenie, čo už má od ostatných. Keby Redimo uznalo váš dom za vhodný do rady siete, pribudne správa „žijem“, podpis denného
  súhrnu a hlas podľa pravidiel. Vypnúť sa to dá zvlášť.
- **Dom sám nikdy nepošle** mená, adresu, telefón, e-mail, polohu, zvuk, obraz, rozhovory, kto je doma, stavy a názvy zariadení,
  heslá a kľúče.
- **Text si pred schválením prečítajte.** Program ho zastaví, keď v ňom spozná meno z vášho domu, telefón, e-mail alebo súradnice.
  Prezývku, ulicu, cudzie meno, heslo v bežnej vete ani to, že ste odcestovali, spoznať nemusí.
- **Čo schválite, dostanú všetky domácnosti** v sieti aj Redimo a ostane im kópia. Späť sa to spoľahlivo vziať nedá. Pod textom je
  len kód vášho domu, komu patrí, vie len Redimo.
- **Vašu internetovú adresu** ostatné domácnosti nevidia, kým si sami nezapnete priame spojenie. Vidia ju servery, cez ktoré sa dom
  pripája, a vidia aj to, s ktorými domami sa spája. Dnes ich prevádzkuje len Redimo. Pri bežnom pripojení adresu neukladajú. Keď sa
  spojenie nepodarí alebo ho ochrana odmietne, môže sa adresa s časom zapísať do bezpečnostného záznamu najviac na tri týždne a v
  zašifrovaných zálohách ostať najviac 85 dní.
- **U vás ležia** aj kópie správ ostatných domácností a váš dom ich posúva ďalej. Najviac 2 GB miesta a 200 MB prenosu denne.

**Kde si to pozriete:** v Proxmoxe vyberte svoj počítač, potom Shell, a napíšte `cd /opt/redimo-domov` a `bin/domov siet stav`.
Vždy ukáže, čo odchádza a čo nikdy, a k tomu stav siete. Texty, ktoré čakajú na vás, ukáže `bin/domov siet odide`. Presné znenie
uvidíte a pošlete príkazom `bin/domov siet posli` a číslom textu.

**Ako to celé vypnúť:** `bin/domov modul vypni siet`, kedykoľvek a hneď. Zastaví sa tým aj domáca skupina, ostatné v dome funguje
ďalej.

## Dvere, brána a alarm hlasom
Hlas ani AI vám dom nikdy neotvoria samy. Smú o to len požiadať a rozhodnete vy.

1. Poviete napríklad „otvor garáž“. Dom odpovie: „Posielam žiadosť do telefónu, potvrďte ju do minúty.“
2. Na telefóne sa ukáže, čo sa má otvoriť a z ktorej miestnosti žiadosť prišla. Ťuknite na **Potvrdiť** alebo
   **Zamietnuť**. Keď neurobíte nič, po minúte žiadosť zanikne a dom to povie v miestnosti, odkiaľ prišla. Povie aj to,
   keď sa žiadosť do telefónu nepodarí poslať.
3. Dom garáž otvorí, po desiatich sekundách sa pozrie, či sa to naozaj stalo, a povie vám to. Správca dostane oznam.

Rovnako sa potvrdzuje odomknutie, vypnutie alarmu, otvorenie vody, polievanie a zapnutie bojlera, kotla či sauny. Zamknúť, zapnúť alarm, zatvoriť vodu či plyn
alebo vypnúť bojler môžete hneď, bez potvrdenia. Plyn sa hlasom otvoriť nedá nikdy. Potvrdenie dverí a alarmu na skutočnom telefóne
prešlo pri skutočnej inštalácii mimo nášho servera, potvrdil to autor projektu. So svojím telefónom ho vyskúšajte, skôr než sa naň spoľahnete.

**Čo na to treba.** Povedzte agentovi, čoho sa to smie týkať a kto smie potvrdzovať. Každý z nich potrebuje vlastný účet v Home
Assistante a ním prihlásenú aplikáciu Home Assistant v telefóne. Mimo domu sa potvrdiť dá, len keď máte v Home Assistante
nastavený prístup z internetu. Kto telefón nemá, môže mať vnútri tlačidlo; dom pri ňom najprv povie, o čo ide.

**Vypínače, pri ktorých z mena nevidno, čo ovládajú,** napríklad „Kanál 1“, dom hlasu sám nedá. Pri novom sa opýta, čo na ňom je.
Ktoré mal už predtým, tie vám raz vymenuje: povedzte agentovi, čo na nich je, on to zapíše.

**Kanály viacnásobného vypínača** s menom od výrobcu („Switch 1“, „Socket 2“, „Kanál 1“ či názov výrobku) ukáže aplikácia
podľa miestnosti, napríklad „Kanál 1 – Obývačka“, bez miestnosti „Kanál 1“. Je to len názov v aplikácii, v Home
Assistante sa nič nemení a hlas pozná vypínač ďalej pod menom z Home Assistantu. Lepšie meno mu dajte v Home Assistante na
stránke zariadenia, dom ho nenahradí. Dom sám premenovať neponúka. O tom, či je vypínač citlivý, rozhoduje vždy jeho pôvodné
meno a druh, nie názov v aplikácii.

**Keď nejde internet,** upozornenie príde len do telefónu, ktorý je na domácej Wi-Fi a má v aplikácii Home Assistant zapnuté
miestne doručovanie upozornení. Skúste si to vopred: odpojte internet a o niečo požiadajte. Tlačidlo vnútri funguje aj bez
internetu.

**Dvere sa zvnútra musia dať vždy otvoriť mechanicky,** kľučkou alebo otočným gombíkom, bez telefónu, hlasu aj elektriny.
Ak to vaše dvere nedovoľujú, zámok k domu nepripájajte.

## Keď chcete niečo zlepšiť: váš agent
Domácnosť môže mať vlastného agenta, napríklad Claude Code alebo Codex. Beží na oddelenom stroji pod vaším účtom. Je v domácej sieti
ako každý iný počítač, ale k domu sa nedostane, lebo nemá jeho heslá. Zmenu len pripraví, rozhodujete vy.

1. **Povedzte, čo chcete.** Napríklad „povedz agentovi, nech sa svetlo na chodbe zhasína skôr“. Želanie sa len zapíše. Heslá ani
   telefónne čísla doň nepatria, prečíta si ho účet AI, v ktorom ste prihlásení.
2. **Spustite agenta.** V Proxmoxe otvorte stroj `redimo-domov-agenti`, záložku Console, a napíšte `domov-agent`. Prvý raz sa v ňom
   prihlásite. Povedzte mu, ktoré želanie má vybaviť. Sám od seba sa nespustí nikdy.
3. **Pozrite si návrh.** V Proxmoxe vyberte svoj počítač, potom Shell, a napíšte `cd /opt/redimo-domov`. `bin/domov navrhy` vypíše
   návrhy a `bin/domov ukaz 3` povie najprv slovami, čo sa zmení a ktoré zariadenia to bude ovládať. Čomu nerozumiete, na to sa agenta
   spýtajte.
4. **Rozhodnite.** `bin/domov schval 3` a slovo „áno“ zmenu nasadí. Dom sa potom skontroluje, a keď niečo nie je v poriadku, vráti
   sa sám. `bin/domov zamietni 3 radšej až po desiatej` ju odmietne. Slová za číslom sú dôvod, agent si ich prečíta.
5. **Rozmysleli ste si to?** `bin/domov vrat 3` vráti dom do stavu pred zmenou, aj po týždni.

Celá táto cesta je hotová, ale na skutočnom počítači ešte nebežala. Zámky, brány, alarm, kamery, uzávery a kotol zmena od agenta
nikdy neovláda, taký návrh dom neprijme. Mená ľudí agent nevidí, len ak ich sami napíšete do želania. Zariadenie s menom v označení,
napríklad „Janina lampa“, preto nepozná, kým ho nepremenujete. Agenta vypne `bin/domov modul vypni agenti`, cesta do domu sa mu
zavrie hneď.

Váš počítač môže v oddelenej skúšobni, ktorá nevidí váš dom ani internet, skúšať riešenia iných domácností. Je vypnutá: zapne
ju `bin/domov skusobna zapni`, ktorý najprv povie, čo robí a čo stojí, a hneď ju zastaví `bin/domov skusobna vypni`. Potrebuje zapnutý
modul `agenti`.

## Kópia mimo domu a zmeny od priateľov: Git
Dom si históriu svojich doplnkov vedie sám, v Gite na stroji `mozog`. Funguje bez internetu a bez účtu a nič v ňom nenastavujete.

**Ak chcete,** pripojíte si k nemu kópiu na GitHube, GitLabe, Codebergu alebo na vlastnom serveri, aj na viacerých naraz. Máte tak
zálohu doplnkov mimo domu a pracovať na nich môže aj priateľ alebo váš agent. **Povinné to nie je**, dom bez nej funguje rovnako. Keď
niektorý hostiteľ vypadne, dom ani ostatné kópie to nezdrží.

1. U hostiteľa si založte **súkromný** a prázdny sklad.
2. V Proxmoxe vyberte svoj počítač, potom Shell, a napíšte `cd /opt/redimo-domov` a `bin/domov git pripoj` s adresou skladu. Dom
   povie, čo odíde, a opýta sa na token alebo ukáže kľúč, ktorý u hostiteľa pridáte. Potom si vyberiete, či má zmeny posielať sám.
3. Čo u hostiteľa pribudne, prinesie `bin/domov git stiahni`. Je to len návrh ako od agenta: `bin/domov ukaz 3` ho ukáže a bez vášho
   `bin/domov schval 3` sa v dome nič nezmení.

**Kto čo uvidí.** Hostiteľ a každý, komu dáte k skladu prístup, uvidí vaše doplnky: názvy izieb a zariadení, zvyky domácnosti a časy
zmien. Vo verejnom sklade každý na svete. Heslá, domáce adresy ani profil domácnosti dom neposiela. Čo do skladu zapíšete sami, nesie
vaše meno a e-mail.

**Zmena pre ostatné domácnosti.** `bin/domov git ponukni` pripraví súbor s jedinou zmenou bez mena, histórie a presného času. Nikam ho
nepošle. Skôr než ho niekomu dáte, prečítajte si ho, môžu v ňom byť názvy izieb alebo zariadení. Cudzí súbor skontroluje `bin/domov git prijmi`, nič z neho nespustí.

Kópiu odpojí `bin/domov git odpoj`. Čo už odišlo, zmažte u hostiteľa sami. Celé je to nové a so skutočným hostiteľom ešte neskúšané.

## Keď dom povie, že niečo „nereaguje“
„Nereaguje“ znamená, že dom povel poslal, ale zariadenie sa neozvalo alebo sa nezmenilo, takže sa naň nespoliehajte.
Pozrite sa, či má prúd alebo nabitú batériu a či nie je vypnuté vypínačom na stene, potom to skúste znova, a ak to
nepomôže, povedzte agentovi jeho meno.

## Keď je hotovo: domácnosť preberáte vy
1. **Vyskúšajte tri veci.** Agent vám ich navrhne podľa toho, čo máte zapnuté, napríklad rozsvietiť povelom alebo
   rozsvietiť s odpojeným internetom. Povedzte mu pravdu, aj keď niečo nejde. Kým nefungujú tri, inštalácia nie je hotová.
2. **Prečítajte si doklad.** Agent vám dá súbor `odovzdanie.html`. Je v ňom, čo váš dom vie, čo mu povedať, čo je vypnuté,
   kto potvrdzuje dvere a alarm, kde sú zálohy a ako aktualizácie odložiť alebo vypnúť. Vytlačte si ho.
3. **Odoberte agentovi prístup.** Kým má v počítači kľúč, dom ešte nie je odovzdaný. Postup vám agent napíše ako poslednú vec, je
   aj v doklade. Keď budete agenta znova potrebovať, prístup mu dáte rovnako ako pri inštalácii.
4. **Overte si to.** V Proxmoxe vyberte svoj počítač, potom Shell, a napíšte `cd /opt/redimo-domov` a
   `bin/domov over 13-odovzdanie`. Chvíľu to potrvá a posledný riadok má povedať, že dom je odovzdaný. Keď je pri niektorom riadku
   ✗, je pri ňom aj rada. Keď na to zabudnete, dom sa v noci skontroluje sám a napíše vám to do Home Assistanta.
5. **Dajte vedieť hosťom.** K hlasovej jednotke si môžete vytlačiť [kartičku](karticka.html). S menom vašej asistentky vám
   ju dá agent spolu s dokladom.

**Prihlasujete sa na počítač vlastným kľúčom aj vy?** `bin/domov pristup` ukáže, kto má prístup, a `bin/domov pristup moj` s
odtlačkom kľúča potvrdí, že je váš. Rovnako sa potvrdzuje ďalší účet, ktorý má práva správcu, aj účet a token v Proxmoxe. Potvrďte
len to, čo ste si vytvorili sami.

Kontrola nájde zabudnutý prístup, nie úmyselne skrytý; kto chce istotu, nainštaluje domácnosť s agentom, ktorému verí, a po
odovzdaní zmení heslo správcu. Robí sa to v tom istom okne Shell príkazom `passwd`.

Domácnosť sa potom každú noc skontroluje sama. Keď niečo nejde dva dni po sebe, napíše vám do Home Assistanta, čo to je a
čo s tým.

**Údaje sú vaše** a viete si ich kedykoľvek vybrať, napríklad keď odchádzate k inému riešeniu. V Proxmoxe vyberte svoj
počítač, potom Shell, a napíšte `cd /opt/redimo-domov` a `bin/domov udaje vyber`. Vznikne jeden zašifrovaný súbor so spoločnými
údajmi domácnosti. Heslá zariadení a účtov v ňom nie sú a osobné veci dostane každý vo vlastnom výpise. Heslo súboru sa ukáže len raz, odpíšte si ho. Súbor si skopírujte do svojho počítača a otvorte v prehliadači,
internet na to netreba. Pre výpis jedného člena rodiny pridajte `--osoba` a jeho id. Po siedmich dňoch sa výpis z
počítača domácnosti sám zmaže. Kde všade údaje sú a čo vo výpise nie je, vysvetľuje [UDAJE.md](UDAJE.md).

## Aktualizácie
Pri inštalácii si vyberiete, čo si dom nainštaluje sám bez ďalšieho pýtania. Kým si nevyberiete, nič nehľadá ani neinštaluje.

- Všetky: nové funkcie aj opravy.
- Len bezpečnostné: iba vydania, ktoré Redimo označí ako bezpečnostné.
- Žiadne: dom nič nehľadá ani neinštaluje. Nové vydania a bezpečnostné opravy si musíte sledovať a nainštalovať sami, inak dom ostane so starou verziou a jej chybami.

Bežnú aktualizáciu dom ohlási deň vopred, bezpečnostnú hodinu vopred. Ak sa upozornenie nepodarí doručiť, napríklad pre poruchu odosielania, pri voľbe Všetky alebo Len bezpečnostné môže dom nainštalovať bezpečnostnú opravu aj bez upozornenia, najskôr deň po jej vydaní. Inštaluje medzi 9:00 a 20:00. Ovládanie domu môže byť pritom na chvíľu nedostupné. Ak sa aktualizácia nepodarí, dom sa sám vráti na predošlú verziu. Vyskúšali sme to na virtuálnom počítači, v skutočnej domácnosti ešte nie.
Pri prvých dvoch voľbách sa dom raz za hodinu pýta GitHubu na nové vydanie. GitHub pritom vidí internetovú adresu vášho pripojenia.
Výber zmeníte kedykoľvek príkazom, ktorý je v doklade o odovzdaní domu, alebo o to požiadajte svojho agenta.
Aktualizácia disk nevymaže, ani keď ju spustíte sami. Disk sa maže len pri inštalácii od začiatku. Dom si pred aktualizáciou uloží snímku, ku ktorej sa vie vrátiť.

## Voliteľné možnosti

Príkaz `bin/domov suhlasy` ukáže osem tém a pri každej možnosti, či je zapnutá. Správca vidí prehľad aj na stránke
Domov v Nastaveniach. Nové možnosti sú vypnuté a aktualizácia na vás nečaká.
Vyberte si napríklad `bin/domov suhlasy kamery`. Pri každej možnosti sa dozviete, komu sa čo ukáže.
Napíšte „áno“ na zapnutie alebo „nie“ na vypnutie. Enter ponechá voľbu bez zmeny a „koniec“ ukončí prechádzanie.
Súhlas môžete odvolať aj priamo, napríklad `bin/domov suhlas obraz_kamery nie`. Vypne sa tým aj upozornenie pri dverách.

## Čo si odložiť
Odložte si to mimo počítača, napríklad vytlačené:
- heslo správcu Proxmox VE,
- obnovovací kód trezora. Bez neho sa po poruche disku heslá domácnosti nemusia dať obnoviť a nemá ho nikto iný, ani Redimo,
- obnovovací kód domácnosti. Vráti prístup správcovi, keď príde o telefón alebo o počítač,
- prihlásenie k miestu, kde sú zálohy,
- kópiu súboru `/etc/redimo-domov/instalacia.json`, ak ho váš počítač má,
- doklad o odovzdaní.
