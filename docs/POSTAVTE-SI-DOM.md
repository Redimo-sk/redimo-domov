# Postavte si dom

**Vývojová verzia.** Použite samostatný počítač, na ktorom nič nepotrebujete: **hneď na začiatku sa vymaže celý jeho disk.**
Zámky, kúrenie a poplachy si najprv vyskúšajte u seba, až potom sa na ne spoliehajte.

Tu je poradie prác od prázdneho počítača po hotový dom a pri každej časti návod, čas, čo sa dá vynechať a ako spoznáte, že je
hotová. Na konci je tabuľka všetkých modulov a integrácií. Nepotrebujete k tomu žiadny iný dom ani nič o ňom vedieť.

## Dve rovnocenné cesty
- **Sami, bez agenta AI:** podľa [NAVOD-SAM.md](NAVOD-SAM.md). Každý príkaz spustíte sami.
- **S agentom AI,** napríklad Claude Code alebo Codex: agentovi dáte [PROMPT.md](../PROMPT.md), on ide podľa
  [NAVOD-AGENT.md](NAVOD-AGENT.md) a čo pri tom robíte vy, je v [NAVOD-CLOVEK.md](NAVOD-CLOVEK.md).

Obe cesty spúšťajú tie isté príkazy a vedú k rovnakému domu. Heslá, kódy a rozhodnutia sú na oboch cestách len vaše. Cestu môžete
zmeniť aj uprostred, program z počítača vždy zistí, čo je hotové.

**Poradie určuje program.** `bin/domov dalsi` povie, čo teraz, a `bin/domov kroky` ukáže stav všetkých krokov. Keď ponúkne iný
krok než tento prehľad, platí program. Kontrola časti je vždy `bin/domov over` s číslom kroku, v Shell počítača z priečinka
`/opt/redimo-domov`. Hotové je, keď má každý riadok ✓.

**Časy** sú z inštalácie na virtuálnom počítači so 4 jadrami a 16 GB pamäte, s vymyslenými zariadeniami. Pomalší počítač alebo
internet ich predĺži. Kde je „nemerali sme“, čas ešte nepoznáme.

## Poradie prác

### 1. Počítač
- **Návod:** [POZIADAVKY.md](POZIADAVKY.md), v [NAVOD-SAM.md](NAVOD-SAM.md) časť Príprava, [integrácia Proxmox](integracie/proxmox.md).
  Veľkosť a rozdelenie strojov opisuje [SERVERY.md](SERVERY.md).
- **Čo urobíte:** vyberiete počítač, zapnete v ňom virtualizáciu a nainštalujete Proxmox VE 9. Počítaču v routeri rezervujete adresu.
- **Čas:** nemerali sme.
- **Vynechať:** nedá sa.
- **Hotové, keď:** v prehliadači na inom počítači otvoríte `https://ADRESA:8006`, napríklad `https://192.0.2.50:8006`, a prihlásite
  sa menom `root`.

### 2. Základ
- **Návod:** [NAVOD-SAM.md](NAVOD-SAM.md), časť Súbory Redimo Domov a kroky `00-pripravenost` až `05-ucty`;
  [integrácia Home Assistant](integracie/home_assistant.md) a [Účty AI](integracie/ucty_ai.md).
- **Čo urobíte:** stiahnete program do `/opt/redimo-domov`. Dom vytvorí tri stroje (`01-stroje`, `02-mozog`), trezor na heslá
  (`03-trezor`) a Home Assistant (`04-ha`). Vy si
  odpíšete obnovovací kód trezora, vytvoríte účet správcu v Home Assistante a vložíte token. Do telefónu si nainštalujete aplikáciu
  Home Assistant a prihlásite sa v nej.
- **Čas:** asi 12 minút práce počítača; prvý štart Home Assistanta môže trvať ďalších 20 minút. Kontrolu počítača `00-pripravenost`
  sme nemerali.
- **Vynechať:** účet AI. Bez neho dom rozumie bežným povelom a krok `05-ucty` prejde tiež. Kľúč pridáte kedykoľvek neskôr.
- **Hotové, keď:** `bin/domov over 04-ha` a `bin/domov over 05-ucty` majú všade ✓.

### 3. Izby a ľudia
- **Návod:** [NAVOD-SAM.md](NAVOD-SAM.md), krok `06-domacnost`; [PROFIL.md](PROFIL.md) a vzor
  [domacnost-vzor/domacnost.json](../domacnost-vzor/domacnost.json).
- **Čo urobíte:** v Home Assistante založíte izby (oblasti). Dom z nich navrhne profil domácnosti: izby, ľudí, meno asistentky a
  moduly. Návrh skontrolujete, prijmete a v konzole stroja `redimo-domov-mozog` založíte domácnosť. Odpíšete si obnovovací kód
  domácnosti.
- **Čas:** asi 2 minúty práce počítača; s odpoveďami si vyhraďte hodinu.
- **Vynechať:** nedá sa, bez profilu dom nevie, kto a kde býva. Aspoň jedna izba a jeden správca stačia, ostatné doplníte neskôr.
- **Hotové, keď:** `bin/domov over 06-domacnost` má všade ✓.

### 4. Zariadenia
- **Návod:** [integrácia Zariadenia](integracie/zariadenia.md) a pri každom výrobcovi jeho návod z tabuľky integrácií nižšie;
  [NAVOD-CLOVEK.md](NAVOD-CLOVEK.md), časť Nové zariadenie.
- **Čo urobíte:** zariadenia pridáte v Home Assistante podľa jeho pokynov a každé zaradíte do izby. Čo pridáte pred krokom
  `06-domacnost`, dostane sa do návrhu profilu. Na zariadenie pridané po kroku `08-hlas` sa dom do piatich minút sám opýta v
  aplikácii Home Assistant, v ktorej je izbe.
- **Čas:** podľa počtu zariadení, nemerali sme.
- **Vynechať:** môžete začať bez zariadení a pridávať ich postupne. Kotol, plyn, vodu, zámok a bránu zapája len odborník.
- **Hotové, keď:** v Home Assistante má každé zariadenie izbu a po kroku `08-hlas` na „Zhasni v kuchyni.“ zhasne svetlo v kuchyni.

### 5. Hlas
- **Návod:** [NAVOD-SAM.md](NAVOD-SAM.md), kroky `07-pamat` a `08-hlas`; [NAVOD-CLOVEK.md](NAVOD-CLOVEK.md), časť Hlasová jednotka
  v izbe; [integrácia Hlasová jednotka](integracie/hlasova_jednotka.md).
- **Čo urobíte:** dom pripraví pamäť, pripomienky, slovenské povely a miestny hlas. Citlivé zariadenia dá mimo dosahu hlasu.
  Hlasovú jednotku zaradíte do izby.
- **Čas:** asi 5 minút.
- **Vynechať:** hlasovú jednotku. Povely sa dajú písať aj hovoriť v aplikácii Home Assistant, v časti Assist.
- **Hotové, keď:** `bin/domov over 08-hlas` má všade ✓ a asistentka v Assist odpovie na „Koľko je hodín?“.

### 6. Kúrenie a svetlá
- **Návod:** [NAVOD-SAM.md](NAVOD-SAM.md), krok `09-moduly`; [MODULY.md](MODULY.md); návody modulov
  [Svetlá](../jadro/moduly/svetla/NAVOD.md) a [Kúrenie](../jadro/moduly/kurenie/NAVOD.md); [integrácia Kúrenie po izbách](integracie/kurenie_izby.md).
- **Čo urobíte:** dom nasadí zapnuté moduly: svetlá, kúrenie, budík, ráno a večer, dohľad a ďalšie z tabuľky modulov. Čo modulu
  chýba, doplníte do profilu, alebo modul vypnete.
- **Čas:** asi 3 minúty.
- **Vynechať:** každý modul okrem `hlas`. Vypne ho `bin/domov modul vypni kurenie` a po ňom `bin/domov sprav 09-moduly`.
- **Hotové, keď:** `bin/domov over 09-moduly` má všade ✓, na „Zhasni všetky svetlá.“ zhasne a na „Koľko je v spálni stupňov?“
  dostanete odpoveď.

### 7. Kamery
- **Návod:** [modul Kamery](../jadro/moduly/kamery/NAVOD.md), [integrácia Kamery](integracie/kamery.md).
- **Čo urobíte:** na modul `kamery` sa návrh profilu opýta sám. Kamery zapíšete do profilu ako rolu `kamery.zoznam`. Snímky v
  aplikácii sú vypnuté, kým nedáte súhlas `obraz_kamery`, obraz pri dverách súhlas `osoba_pri_dverach`.
- **Čas:** nemerali sme.
- **Vynechať:** celé. Bez kamier dom funguje rovnako.
- **Hotové, keď:** `bin/domov over 09-moduly` nemá pri module kamery ✗.

### 8. Aplikácia a tablet
- **Návod:** [integrácia Aplikácia Home Assistant](integracie/ha_aplikacia.md), [integrácia Aplikácia Redimo Domov](integracie/aplikacia_redimo.md),
  [NAVOD-CLOVEK.md](NAVOD-CLOVEK.md), časť Rodina a domy.
- **Čo urobíte:** potvrdzovanie a upozornenia idú cez aplikáciu Home Assistant z časti 2. Dom spustí v domácej sieti server vlastnej
  aplikácie (krok `15-aplikacia`). Tablet na stene prihlásite vlastným účtom a vo formulári Členovia ho pridáte ako dieťa so všetkými
  izbami. Na tablete nič nepotvrdzujte.
- **Čas:** asi minúta.
- **Vynechať:** tablet. Vlastná aplikácia Redimo Domov má hotové obrazovky, telefón sa k nej v tejto verzii ešte nepripojí.
- **Hotové, keď:** `bin/domov over 15-aplikacia` má všade ✓ a v aplikácii Home Assistant vám príde otázka na nové zariadenie.

### 9. Členovia a súhlasy
- **Návod:** [CLENOVIA.md](CLENOVIA.md), [NAVOD-CLOVEK.md](NAVOD-CLOVEK.md), časti Rodina a domy a Voliteľné možnosti; [UDAJE.md](UDAJE.md).
- **Čo urobíte:** každý člen dostane vlastný účet v Home Assistante a správca mu vo formulári Členovia určí úlohu. Správca si vyberie
  telefón na potvrdzovanie: Nastavenia, Zariadenia a služby, Redimo Domov, Nastaviť, Môj telefón na potvrdzovanie. Voliteľné
  možnosti prejdete príkazom `bin/domov suhlasy`.
- **Čas:** pár minút na človeka, nemerali sme.
- **Vynechať:** ďalších členov aj všetky voliteľné možnosti. Kým nepoviete áno, sú vypnuté.
- **Hotové, keď:** člen sa prihlási v aplikácii Home Assistant vo svojom telefóne a `bin/domov suhlasy` ukáže vaše voľby.

### 10. Zálohy a obnova
- **Návod:** [NAVOD-SAM.md](NAVOD-SAM.md), krok `12-zalohy`; [ZALOHY.md](ZALOHY.md); [integrácia Miesto na zálohy](integracie/ulozisko_zaloh.md).
- **Čo urobíte:** vyberiete iný disk, sieťový alebo USB disk. Dom nastaví dennú zálohu, vy spustíte prvú a dom vyskúša obnovu.
  Obnovu po výmene disku opisuje [ZALOHY.md](ZALOHY.md), časť Obnova po výmene disku. Bez agenta spustíte tie isté príkazy sami:
  súbory stiahnete ako v časti 2, vrátite `/etc/redimo-domov/instalacia.json` a až potom spustíte `bin/domov sprav 01-stroje`.
- **Čas:** asi 25 minút aj s prvou zálohou a skúškou obnovy.
- **Vynechať:** zálohu smiete odložiť príkazom `bin/domov zalohy odlozit`. Pri poruche disku potom prídete o nastavenie domu, jeho
  pamäť aj heslá. Nočná kontrola aj doklad to budú pripomínať.
- **Hotové, keď:** `bin/domov over 12-zalohy` má všade ✓.

### 11. Voliteľné časti a odovzdanie
- **Návod:** [NAVOD-SAM.md](NAVOD-SAM.md), kroky `10-agenti` až `13-odovzdanie`; [integrácia Agent domácnosti](integracie/agent_domacnosti.md),
  [Sieť domácností](integracie/siet_domacnosti.md), [Git](integracie/git_hostitel.md), [Služby](integracie/sluzby.md),
  [Aktualizácie](integracie/aktualizacie.md).
- **Čo urobíte:** rozhodnete o agentovi domácnosti (krok `10-agenti`). Kroky `16-git` a `17-sluzby` prejdú samy a na nič sa
  nepýtajú. Kroky `11-kanal` a `14-siet` bez pozvánky nič nespustia. Vyberiete aktualizácie, napríklad `bin/domov suhlas aktualizacie bezpecnostne`. Dom sa
  celý skontroluje, pripraví doklad a vy vyskúšate tri veci.
- **Čas:** agent asi minúta, Git a služby po 20 sekúnd, odovzdanie asi 3 minúty; `11-kanal` a `14-siet` sme nemerali.
- **Vynechať:** agenta, kópiu doplnkov u hostiteľa Gitu aj služby. Podporu a sieť domácností nechajte vypnuté, kým na ne nemáte
  pozvánku. Odovzdanie vynechať nejde.
- **Hotové, keď:** `bin/domov over 13-odovzdanie` povie v poslednom riadku, že dom je odovzdaný. S agentom to povie až po tom, čo
  mu odoberiete prístup.

### 12. Ďalší dom
- **Návod:** tento prehľad znova od časti 1; [NAVOD-CLOVEK.md](NAVOD-CLOVEK.md), časť Rodina a domy.
- **Čo urobíte:** druhý dom, napríklad chatu, postavíte na vlastnom počítači celý od začiatku. Nepotrebuje nič z prvého domu, má
  vlastný trezor, vlastné kódy a vlastné zálohy.
- **Čas:** ako prvý dom.
- **Vynechať:** celé. Spojenie domov do domácej skupiny v tejto verzii ešte nejde, čaká na sieť domácností.
- **Hotové, keď:** v druhom dome `bin/domov over 13-odovzdanie` povie, že dom je odovzdaný. `bin/domov skupina stav` povie, že
  dom je sám.

## Bezpečnosť a súhlas
- Odomknutie, otvorenie brány, vypnutie alarmu, otvorenie vody a zapnutie ohrevu vždy čakajú na potvrdenie človeka v telefóne.
  Hlas ani AI ich samy nespustia ([NAVOD-CLOVEK.md](NAVOD-CLOVEK.md), časť Dvere, brána a alarm hlasom).
- Pri úniku plynu dom sám nič nespína, ani uzáver, ani svetlá. Upozorní a opakuje to ([modul Dohľad](../jadro/moduly/dohlad/NAVOD.md)).
- Čo posiela údaje mimo domu, počúva, sleduje, kto je doma, alebo polohu človeka, je na začiatku vypnuté. Zapne sa až vaším áno:
  `bin/domov suhlas <vec> ano`, vypne `bin/domov suhlas <vec> nie`. Kto nesúhlasí, tomu táto časť nebeží a ostatné ide ďalej.

## Moduly
Modul zapnete príkazom zo stĺpca „Ako sa zapne“ a potom `bin/domov sprav 09-moduly`. Keď stĺpec menuje aj iný krok, spustite
po ňom aj ten. Vypnete ho
`bin/domov modul vypni <modul>`. Kontrola modulu je `bin/domov over 09-moduly`: pri zapnutom module nesmie byť ✗. K nej patrí veta
zo stĺpca „Ako sa overí“.

| Modul | Čo robí | Čo potrebuje | Návod | Ako sa zapne | Ako sa overí |
|---|---|---|---|---|---|
| `hlas` | hlásenia, miestny prepis a hlas; ostatné moduly stoja na ňom | nič | [Hlas](../jadro/moduly/hlas/NAVOD.md) | vždy zapnutý, krok `08-hlas` | `bin/domov over 08-hlas`; „Dobrú noc.“ |
| `svetla` | svetlá hlasom, zabudnuté svetlá, pohyb, film, scény | svetlá v izbách | [Svetlá](../jadro/moduly/svetla/NAVOD.md) | `bin/domov modul zapni svetla` | „Ktoré svetlá svietia?“ |
| `budik` | zobudí svetlom a zvukom | reproduktor | [Budík](../jadro/moduly/budik/NAVOD.md) | `bin/domov modul zapni budik` | „Zobuď ma o dvadsať minút.“ |
| `kurenie` | teplota podľa času, kotol podľa izieb | termostaty v izbách | [Kúrenie](../jadro/moduly/kurenie/NAVOD.md) | `bin/domov modul zapni kurenie` | „Koľko je v spálni stupňov?“ |
| `rano_vecer` | ranný prehľad a dobrá noc | nič; počasie a kalendár sa hodia | [Ráno a večer](../jadro/moduly/rano_vecer/NAVOD.md) | `bin/domov modul zapni rano_vecer` | „Dobré ráno.“ |
| `odchod` | pri odchode zhasne a pripomenie otvorené | nič; samočinne telefóny ľudí | [Odchod](../jadro/moduly/odchod/NAVOD.md) | `bin/domov modul zapni odchod` | „Odchádzame.“ |
| `dohlad` | voda, dym, plyn, mraznička, okná, batérie, spotreba | snímače; na spotrebu vodomer alebo elektromer | [Dohľad](../jadro/moduly/dohlad/NAVOD.md) | `bin/domov modul zapni dohlad` | „Je všetko v poriadku?“ |
| `pamat` | zapamätá si a pripomenie | nič; na hľadanie podľa významu účet AI a súhlas `pamat_vyznam` | [Pamäť](../jadro/moduly/pamat/NAVOD.md) | `bin/domov modul zapni pamat`, krok `07-pamat` | „Zapamätaj si, že náhradné kľúče sú u susedov.“ |
| `samokontrola` | skúša hlas, povie, čo je v neporiadku, stráži náklady na AI | nič | [Samokontrola](../jadro/moduly/samokontrola/NAVOD.md) | `bin/domov modul zapni samokontrola` | „Čo je v neporiadku?“ |
| `nakup` | nákupný zoznam hlasom a v aplikácii | nič | [Nákup](../jadro/moduly/nakup/NAVOD.md) | `bin/domov modul zapni nakup` | „Pridaj mlieko na nákup.“ |
| `casovac` | minútky, ktoré prežijú reštart | nič | [Minútky](../jadro/moduly/casovac/NAVOD.md) | `bin/domov modul zapni casovac` | „Koľko ostáva?“ po novej minútke |
| `spotrebice` | práčka skončila, vysávač upratuje | zásuvka s meraním, spotrebič alebo vysávač | [Spotrebiče](../jadro/moduly/spotrebice/NAVOD.md) | `bin/domov modul zapni spotrebice` | „Skončila už práčka?“ |
| `vzduch` | vlhkosť, vetranie, čistička | vlhkomer; na odsávanie ventilátor | [Vzduch](../jadro/moduly/vzduch/NAVOD.md) | `bin/domov modul zapni vzduch` | „Aký je tu vzduch?“ |
| `ucenie` | správca naučí dom nepochopené vety | súhlas `ucenie`, miesto na návrhy z kroku `10-agenti`; na pomoc agenta súhlas `ucenie_agent` | [Učenie](../jadro/moduly/ucenie/NAVOD.md) | `bin/domov suhlas ucenie ano` | „Čomu si nerozumela?“ |
| `pritomnost` | kto je doma podľa telefónu v domácej sieti | súhlas; v profile osoba `person.…` s účtom člena | [Kto je doma](MODULY.md#kto-je-doma-podľa-domácej-siete), [integrácia](integracie/pritomnost_siet.md) | `bin/domov suhlas pritomnost ano`; člen si vyberie telefón | „Kto je doma?“ |
| `otazky` | bežné otázky bez účtu AI a bez internetu | nič | [Otázky](../jadro/moduly/otazky/NAVOD.md) | `bin/domov modul zapni otazky` | „Čo vieš?“ |
| `pocasie` | výstrahy pred vetrom, mrazom a poľadovicou | predpoveď; na minulé merania vonkajšia stanica | [Počasie](../jadro/moduly/pocasie/NAVOD.md) | `bin/domov modul zapni pocasie` | „Mrzlo v noci?“ |
| `prosba` | poprosí jedného človeka doma o pomoc | súhlas; osobný telefón alebo údaj o izbe | [Prosba](../jadro/moduly/prosba/NAVOD.md) | `bin/domov suhlas prosba ano` | „O čo si ma dnes poprosila?“ |
| `odkazy` | súkromné odkazy pre členov | súhlas; vlastný účet príjemcu | [Odkazy](../jadro/moduly/odkazy/NAVOD.md) | `bin/domov suhlas odkazy ano` | „Odkáž mame, že prídem neskôr.“ |
| `filmy` | výber a prehrávanie filmov z domácej knižnice | súhlas, knižnica, modul `tv` | [Filmy](../jadro/moduly/filmy/NAVOD.md) | `bin/domov suhlas filmy ano` | „Čo si dnes pozrieme?“ |
| `tv` | televízor hlasom | televízor | [Televízor](../jadro/moduly/tv/NAVOD.md) | `bin/domov modul zapni tv` | „Čo beží v televízore?“ |
| `hudba` | rádio a vlastná hudba | reproduktor | [Hudba](../jadro/moduly/hudba/NAVOD.md) | `bin/domov modul zapni hudba` | „Pusti rádio.“ |
| `zavlaha` | polievanie po okruhoch; otvorenie vody potvrdí človek | ventily alebo vypínače okruhov | [Závlaha](../jadro/moduly/zavlaha/NAVOD.md) | `bin/domov modul zapni zavlaha` | „Kedy sa bude polievať?“ |
| `kamery` | napíše, že kamera nedáva obraz | kamera v role `kamery.zoznam`; snímky so súhlasom `obraz_kamery` | [Kamery](../jadro/moduly/kamery/NAVOD.md) | `bin/domov modul zapni kamery` | odpojená kamera sa po hodine ohlási v telefóne |
| `agenti` | želania a návrhy agenta domácnosti | predplatné Claude alebo ChatGPT | [Agenti](../jadro/moduly/agenti/NAVOD.md) | `bin/domov modul zapni agenti`, potom krok `10-agenti` | `bin/domov over 10-agenti` |
| `siet` | sieť domácností | pozvánka a súhlas | [SIET.md](SIET.md), [integrácia](integracie/siet_domacnosti.md) | `bin/domov siet suhlasim`, len s pozvánkou, krok `14-siet` | `bin/domov siet stav` |
| `kanal` | spojenie s podporou | kľúč Redima vo vydaní; v tejto verzii nebeží | [KANAL.md](KANAL.md), [integrácia](integracie/kanal.md) | nezapínajte | `bin/domov kanal stav` |
| `portal` | zatiaľ nič, pripravujeme ho | nič | [ARCHITEKTURA.md](ARCHITEKTURA.md) | nezapínajte | netreba |

## Integrácie
Integrácia je všetko, s čím sa dom spája. Zariadenie alebo službu pridáte v Home Assistante (Nastavenia, Zariadenia a služby),
pokiaľ stĺpec „Ako sa zapne“ nehovorí inak. Návod k jednej vypíše aj počítač: `bin/domov navod <kľúč>`. Internet, účty, cenu a kde
ostávajú údaje uvádza [integracie/README.md](integracie/README.md).

| Integrácia | Čo potrebuje | Návod | Ako sa zapne | Ako sa overí |
|---|---|---|---|---|
| `proxmox` | počítač podľa POZIADAVKY.md, USB kľúč | [Proxmox VE](integracie/proxmox.md) | inštalácia z USB kľúča, časť 1 | `bin/domov over 00-pripravenost` |
| `home_assistant` | stroj `ha`, účet správcu, token | [Home Assistant](integracie/home_assistant.md) | krok `04-ha` | `bin/domov over 04-ha` |
| `ha_aplikacia` | telefón, účet člena v Home Assistante | [Aplikácia Home Assistant](integracie/ha_aplikacia.md) | prihlásenie v aplikácii; príchod a poloha so súhlasmi `pritomnost_aplikacia` a `poloha` | príde otázka na nové zariadenie |
| `hlasova_jednotka` | jednotka s mikrofónom a reproduktorom | [Hlasová jednotka](integracie/hlasova_jednotka.md) | pridať v Home Assistante, zaradiť do izby, krok `09-moduly` | budiace slovo a „Koľko je hodín?“ |
| `miestny_hlas` | krok `08-hlas` | [Miestny hlas](integracie/miestny_hlas.md) | zapne ho krok `08-hlas` sám | „zapni svetlo v obývačke“ v Assist |
| `esphome_hlas` | jednotka s programom ESPHome | [ESPHome hlas](integracie/esphome_hlas.md) | pridať v Home Assistante, krok `08-hlas` | budiace slovo z výpisu kroku a „Koľko je hodín?“ |
| `wyoming` | iný počítač doma s prepisom alebo hlasom | [Wyoming](integracie/wyoming.md) | podľa návodu, krok `08-hlas` | „Koľko je hodín?“ v Assist |
| `google_cloud` | kľúč API Google, platený | [Google Cloud](integracie/google_cloud.md) | kľúč do trezoru, súhlasy `prepis_uctom` a `prirodzeny_hlas` | `bin/domov over 08-hlas` |
| `zariadenia` | zariadenia v izbách | [Zariadenia](integracie/zariadenia.md) | pridať v Home Assistante, dom sa opýta na izbu | „Zhasni v kuchyni.“ |
| `tuya` | účet Smart Life alebo Tuya, internet | [Tuya](integracie/tuya.md) | pridať v Home Assistante | „Zapni svetlo v kuchyni.“ |
| `localtuya` | účet Tuya len raz | [LocalTuya](integracie/localtuya.md) | podľa návodu | „Zapni svetlo v kuchyni.“ s odpojeným internetom |
| `sonoff_ewelink` | pri Wi-Fi účet eWeLink | [Sonoff](integracie/sonoff_ewelink.md) | pridať v Home Assistante | „Zapni svetlo v kuchyni.“ |
| `broadlink` | prevodník Broadlink | [Broadlink](integracie/broadlink.md) | pridať v Home Assistante, naučiť kódy | „Zapni televízor.“ |
| `xiaomi` | pri Wi-Fi účet Xiaomi | [Xiaomi](integracie/xiaomi.md) | pridať v Home Assistante | „Aký je tu vzduch?“ |
| `lg_thinq` | účet LG ThinQ, internet | [LG ThinQ](integracie/lg_thinq.md) | pridať v Home Assistante | „Skončila už práčka?“ |
| `roomba` | robot, pri pridaní účet iRobot Home | [Roomba](integracie/roomba.md) | pridať v Home Assistante | „Povysávaj.“ a „Vysávač domov.“ |
| `zigbee` | prijímač Zigbee | [Zigbee](integracie/zigbee.md) | pridať v Home Assistante | „Je otvorené okno?“ pri otvorenom okne |
| `mqtt` | krok `04-ha` | [MQTT](integracie/mqtt.md) | zapne ho krok `04-ha` sám | zariadenie v Home Assistante v časti MQTT |
| `meteostanica` | stanica pri dome | [Meteostanica](integracie/meteostanica.md) | pridať v Home Assistante | „Mrzlo v noci?“ |
| `kurenie_izby` | termostaty; kotol zapája odborník | [Kúrenie po izbách](integracie/kurenie_izby.md) | termostaty v izbách, kotol v role `kurenie.kotol`; `mraz_cykly` len po posúdení kúrenárom | „Prečo sa nekúri?“ |
| `victron` | zariadenie Victron v domácej sieti | [Victron](integracie/victron.md) | pridať v Home Assistante, len čítanie | výroba a odber v časti Energia |
| `tlaciaren_ipp` | sieťová tlačiareň | [Tlačiareň](integracie/tlaciaren_ipp.md) | pridať v Home Assistante | stav a náplne v Home Assistante |
| `adguard` | AdGuard Home | [AdGuard](integracie/adguard.md) | podľa návodu | `bin/domov over` nehlási, že nejde internet |
| `ping_smerovac` | telefóny s pevnou adresou alebo smerovač | [Ping a smerovač](integracie/ping_smerovac.md) | pridať v Home Assistante; súhlas `pritomnost` alebo súhlas člena | „Kto je doma?“ |
| `merace_energii` | merač elektriny, vody alebo plynu | [Merače energií](integracie/merace_energii.md) | pridať v Home Assistante, role `spotreba.vodomer` a `spotreba.elektromer` | pustená voda zvýši spotrebu v Home Assistante |
| `sprava_budovy` | súhlas správcu budovy, KNX alebo Modbus | [Správa budovy](integracie/sprava_budovy.md) | podľa správcu budovy | „Koľko je v obývačke stupňov?“ |
| `pocasie` | služba počasia | [Počasie](integracie/pocasie.md) | pridať v Home Assistante; prach so súhlasom `ovzdusie` | „Dobré ráno.“ |
| `kalendar` | kalendár v Home Assistante | [Kalendár](integracie/kalendar.md) | spoločný kalendár v profile; osobný so súhlasom `osobny_kalendar` | udalosť na zajtra a „Dobrú noc.“ |
| `google_kalendar` | účet Google, vlastný klient OAuth | [Google Kalendár](integracie/google_kalendar.md) | pridať v Home Assistante | udalosť na zajtra v časti Kalendár |
| `miestne_zoznamy` | nič | [Miestne zoznamy](integracie/miestne_zoznamy.md) | pripraví ich dom sám | „Pridaj mlieko na nákup.“ |
| `google_pocasie` | kľúč API Google, platený; Google dostane polohu domu | [Google počasie](integracie/google_pocasie.md) | pridať v Home Assistante; prach so súhlasom `ovzdusie` | „Dobré ráno.“ |
| `cas_cesty` | pri Google kľúč API | [Čas cesty](integracie/cas_cesty.md) | pridať v Home Assistante, len pevné miesta | senzor ukazuje minúty |
| `kniznica_filmov` | knižnica filmov, modul `tv` | [Knižnica filmov](integracie/kniznica_filmov.md) | modul `filmy` so súhlasom `filmy` | „Čo si dnes pozrieme?“ |
| `google_cast` | reproduktory Google Cast | [Google Cast](integracie/google_cast.md) | pridať v Home Assistante | „Pusti rádio v kuchyni“ |
| `google_asistent` | účet Google a Home Assistant Cloud, platený | [Google Asistent](integracie/google_asistent.md) | pripája len človek podľa návodu | `bin/domov over 08-hlas`, v Google Home nie je zámok |
| `alexa` | účet Amazon a Home Assistant Cloud, platený | [Alexa](integracie/alexa.md) | pripája len človek podľa návodu | `bin/domov over 08-hlas`, v aplikácii Alexa nie je zámok |
| `youtube` | účet Google, vlastný klient OAuth | [YouTube](integracie/youtube.md) | pripája len človek v Home Assistante | senzor kanála má posledné video |
| `music_assistant` | pri hudobnej službe jej účet | [Music Assistant](integracie/music_assistant.md) | podľa návodu | „Pusti rádio v obývačke“ |
| `dlna` | zariadenie DLNA | [DLNA](integracie/dlna.md) | pridať v Home Assistante | „Pusti rádio“ |
| `android_tv_remote` | televízor s Google TV alebo Android TV | [Android TV](integracie/android_tv_remote.md) | pridať v Home Assistante; pokoj pri filme so súhlasom `tv_pozeranie` | „Zapni televízor“ |
| `tcl` | televízor TCL | [TCL](integracie/tcl.md) | podľa systému televízora | „Zapni televízor“ |
| `smartthings` | účet Samsung | [SmartThings](integracie/smartthings.md) | pridať v Home Assistante | „Čo beží v televízore?“ |
| `jellyfin` | server Jellyfin | [Jellyfin](integracie/jellyfin.md) | pridať v Home Assistante, modul `filmy` so súhlasom `filmy` | „Čo si dnes pozrieme?“ |
| `kamery` | kamera v Home Assistante | [Kamery](integracie/kamery.md) | modul `kamery`; snímky so súhlasmi `obraz_kamery` a `osoba_pri_dverach` | `bin/domov over 09-moduly` |
| `go2rtc` | kamera | [go2rtc](integracie/go2rtc.md) | podľa návodu | obraz naskočí do pár sekúnd |
| `kamera_rtsp_onvif` | účet v kamere | [Kamera RTSP a ONVIF](integracie/kamera_rtsp_onvif.md) | pridať v Home Assistante | obraz v Home Assistante |
| `frigate` | disk na záznam | [Frigate](integracie/frigate.md) | podľa návodu | obraz kamier z Frigate v Home Assistante |
| `pritomnost_siet` | modul `pritomnost`, účet člena | [Kto je doma podľa Wi-Fi](integracie/pritomnost_siet.md) | `bin/domov suhlas pritomnost ano`, člen si vyberie telefón | člen vidí, či ho dom v sieti vidí |
| `verejne_udaje` | internet | [Verejné údaje](integracie/verejne_udaje.md) | súhlas `hladanie_vo_svete` | „Aký je kurz dolára?“ |
| `ucty_ai` | kľúč API, platený | [Účty AI](integracie/ucty_ai.md) | kľúč do trezoru, kroky `05-ucty` a `08-hlas` | `bin/domov over 05-ucty` |
| `agent_domacnosti` | predplatné Claude alebo ChatGPT | [Agent domácnosti](integracie/agent_domacnosti.md) | `bin/domov modul zapni agenti`, krok `10-agenti` | `bin/domov over 10-agenti` |
| `ulozisko_zaloh` | iný disk, sieťový alebo USB disk | [Miesto na zálohy](integracie/ulozisko_zaloh.md) | krok `12-zalohy` | `bin/domov over 12-zalohy` |
| `google_disk` | účet Google, vlastný klient OAuth | [Google Disk](integracie/google_disk.md) | pripája len človek v Home Assistante | pri poslednej zálohe je miesto Google Drive |
| `google_fotky` | účet Google, vlastný klient OAuth | [Google Fotky](integracie/google_fotky.md) | pripája len človek v Home Assistante | album v Home Assistante |
| `aktualizacie` | internet | [Aktualizácie](integracie/aktualizacie.md) | `bin/domov suhlas aktualizacie vsetky` alebo `bezpecnostne`, `ziadne` | `bin/domov aktualizacia` |
| `git_hostitel` | súkromný prázdny sklad u hostiteľa | [Git](integracie/git_hostitel.md) | `bin/domov git pripoj <adresa>`, len človek | `bin/domov git stav` |
| `sluzby` | služba v domácej sieti | [Služby](integracie/sluzby.md) | `bin/domov sluzba pridaj <adresa>`, správca potvrdí v telefóne | `bin/domov sluzba stav` |
| `kanal` | podpora, v tejto verzii nebeží | [Podpora](integracie/kanal.md) | nezapínajte | `bin/domov kanal stav` |
| `siet_domacnosti` | pozvánka a Redimo ID | [Sieť domácností](integracie/siet_domacnosti.md) | po prečítaní `bin/domov siet stav` príkaz `bin/domov siet suhlasim` | `bin/domov siet stav` |
| `aplikacia_redimo` | balík pre Android z neskoršieho vydania | [Aplikácia Redimo Domov](integracie/aplikacia_redimo.md) | krok `15-aplikacia`, telefón `bin/domov aplikacia pozvi` | `bin/domov over 15-aplikacia` |
