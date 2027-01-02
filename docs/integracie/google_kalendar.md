# Google Kalendár a Google Úlohy

## Na čo to je
Kalendár Google pripojený v Home Assistante dom číta tak ako každý iný kalendár: ráno a večer vopred povie, čo vás čaká, a spozná
voľno a dovolenku ([kalendar.md](kalendar.md)). Google Úlohy ukáže Home Assistant ako zoznamy úloh. Nákup a pripomienky domu
ostávajú v miestnych zoznamoch ([miestne_zoznamy.md](miestne_zoznamy.md)), do Google Úloh dom sám nič nepíše.

## Čo potrebujete
- Účet Google a kalendár, ktorý chcete v dome vidieť. Zapnutý modul `rano_vecer`.
- **Kde si vytvoríte prístup:** vlastný projekt v Google Cloud Console (console.cloud.google.com). V ňom zapnete Google Calendar
  API, prípadne Google Tasks API, vyplníte obrazovku súhlasu OAuth a vytvoríte prihlasovacie údaje klienta OAuth podľa návodu
  Home Assistanta. Prístup nepožičiavajte od nikoho iného a nepoužívajte cudzí projekt.
- **Najmenšie oprávnenia:** pri kalendári zvoľte v Home Assistante prístup len na čítanie, dom udalosti len číta. Pripojte len
  kalendáre, ktoré má dom vidieť. Google Úlohy iný rozsah než čítanie aj zápis neponúkajú, pripojte ich len vtedy, keď ich naozaj
  chcete mať v Home Assistante.
- **Kľúč zadávate sami:** identifikátor a tajomstvo klienta OAuth vložíte sami do formulára Home Assistanta (Prihlasovacie údaje
  aplikácie). Home Assistant ich drží na stroji `ha`. Keď si chcete nechať kópiu, tak len v trezore domácnosti: v konzole stroja
  `mozog` `domov-trezor vloz GOOGLE_OAUTH_KLIENT`. Nie v poznámkach, v e-maile ani v správe agentovi.
- **Cena:** Google Calendar API a Google Tasks API pri bežnom používaní domácnosti nič nestoja a platobné údaje nepotrebujú.

## Postup pre človeka
1. V Google Cloud Console si založte projekt, zapnite Google Calendar API (a Google Tasks API, ak chcete úlohy) a vytvorte
   klienta OAuth presne podľa oficiálnej dokumentácie Home Assistanta nižšie. Aplikáciu na obrazovke súhlasu zverejnite, inak
   Google prihlásenie po siedmich dňoch zruší.
2. V Home Assistante otvorte Nastavenia, Zariadenia a služby, Pridať integráciu, Google Calendar. Prihláste sa svojím účtom Google
   a pri kalendári zvoľte prístup len na čítanie. Google Úlohy pridáte rovnako cez Google Tasks.
3. Spoločné kalendáre zapíšte do profilu ako rolu `kalendar.rodina`, osobné ako `kalendar.osobne` ([kalendar.md](kalendar.md)).
4. Spustite `bin/domov sprav 09-moduly`.
5. Osobný kalendár v prehľade dňa: `bin/domov suhlas osobny_kalendar ano`, potom ho každý člen sám potvrdí v telefóne.

## Postup pre agenta
- Smie: navrhnúť roly `kalendar.rodina` a `kalendar.osobne` do profilu a spustiť `bin/domov sprav 09-moduly`.
- Projekt Google, klienta OAuth ani prihlásenie nevytvára, nepýta, nečíta ani nevypisuje. Obsah udalostí a úloh nečíta.
- O súhlas `osobny_kalendar` sa len opýta. Odpoveď zapíše až po áno alebo nie človeka.

## Nastavenie v Redimo Domov
Roly a správanie modulu sú rovnaké ako pri každom kalendári ([kalendar.md](kalendar.md), [modul Ráno a
večer](../../jadro/moduly/rano_vecer/NAVOD.md)). Súkromné udalosti a udalosti so zmeškaným hovorom dom v prehľade vynechá.
Zoznamy Google Úloh moduly nepoužívajú.

## Ako overíte, že to funguje
V Google Kalendári si pridajte udalosť na zajtra. Keď ju Home Assistant ukáže v časti Kalendár, povedzte „Dobrú noc.“ alebo večer
počkajte na pripomenutie zajtrajška. Google Úlohy uvidíte v Home Assistante v časti Zoznamy úloh.

## Časté chyby
- **Po týždni kalendár prestal fungovať:** aplikácia na obrazovke súhlasu ostala v testovacom režime. Zverejnite ju a v Home
  Assistante sa prihláste znova.
- **Home Assistant hlási chybu prihlásenia:** API nie je v projekte zapnuté, alebo ste klienta OAuth medzitým zmazali.
- **Chýbajú udalosti:** kalendár nie je v profile ako rola, alebo na ten deň nič nie je.

## Ako to odpojiť a vymazať
Rolu odstráňte z profilu (`bin/domov navrh-profilu --uprav`, potom `bin/domov prijmi-profil`). V Home Assistante zmažte integrácie
Google Calendar a Google Tasks a v Prihlasovacích údajoch aplikácie aj klienta. Osobný kalendár vypne
`bin/domov suhlas osobny_kalendar nie`.
- **Odvolanie prístupu:** na stránke myaccount.google.com, Zabezpečenie, Aplikácie tretích strán s prístupom k účtu, odoberte
  prístup svojho projektu. V Google Cloud Console zmažte klienta OAuth alebo celý projekt. Kópiu v trezore odstráni
  `domov-trezor odober GOOGLE_OAUTH_KLIENT`.

## Súkromie a čo odchádza von
Redimo Domov z kalendára nič neposiela. Home Assistant si udalosti a úlohy sťahuje od Googlu a Google vidí internetovú adresu
domácnosti. Udalosti ostávajú u Googlu podľa jeho podmienok. Osobný kalendár člena dom ukáže v prehľade dňa len po súhlase
`osobny_kalendar` a osobnom potvrdení v telefóne. Čo z rozhovoru dostane účet AI, vymenúva [UDAJE.md](../UDAJE.md).

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/google/
- https://www.home-assistant.io/integrations/google_tasks/
- https://developers.google.com/calendar/api/guides/overview

## Overené
Modul `rano_vecer` prešiel v Home Assistante s vymyslenými kalendármi. Skutočný kalendár Google, Google Úlohy a názvy ponúk v
Google Cloud Console: zatiaľ neoverené na zariadení.
