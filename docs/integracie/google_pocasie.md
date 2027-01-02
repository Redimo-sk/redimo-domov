# Google Počasie a kvalita ovzdušia

## Na čo to je
Predpoveď z integrácie Google Weather použije dom ako každú inú predpoveď v Home Assistante: na výstrahy, počasie v rannom prehľade
a pripomienku vetrania ([pocasie.md](pocasie.md)). Prach vonku z integrácie Google Air Quality je náhradný údaj, keď nemáte
vlastný snímač, a dom ho použije až po súhlase `ovzdusie`.

## Čo potrebujete
- Účet Google a platobný účet v Google Cloud.
- **Kde si vytvoríte prístup:** vlastný projekt v Google Cloud Console (console.cloud.google.com). V ňom zapnete Weather API,
  prípadne Air Quality API, a v časti Prihlasovacie údaje vytvoríte kľúč API.
- **Najmenšie oprávnenia:** kľúč obmedzte v jeho nastavení len na Weather API a Air Quality API. Iné rozhrania Google s ním nesmú
  ísť. Na každú službu môžete mať aj vlastný kľúč.
- **Kľúč zadávate sami:** kľúč vložíte sami do formulára Home Assistanta, ten ho drží na stroji `ha`. Keď si chcete nechať kópiu,
  tak len v trezore domácnosti: v konzole stroja `mozog` `domov-trezor vloz GOOGLE_MAPS_KLUC`.
- **Cena:** služby sú platené podľa počtu požiadaviek, Google každý mesiac časť požiadaviek neúčtuje. Bez platobného účtu kľúč
  nefunguje. V Google Cloud si nastavte rozpočet s upozornením a denný limit požiadaviek (kvótu), aby sa účet nemohol minúť.

## Postup pre človeka
1. V Google Cloud Console si založte projekt, pripojte platobný účet, zapnite Weather API a Air Quality API a vytvorte kľúč API.
   Obmedzte ho na tieto dve rozhrania a nastavte rozpočet a kvótu.
2. V Home Assistante otvorte Nastavenia, Zariadenia a služby, Pridať integráciu, Google Weather, vložte kľúč a polohu domu.
   Rovnako pridajte Google Air Quality.
3. Predpoveď zapíšte do profilu ako rolu `pocasie.domov`, prach ako `vzduch.prach_internet` ([pocasie.md](pocasie.md)).
4. `bin/domov modul zapni pocasie` a `bin/domov sprav 09-moduly`.
5. Prach z internetu zapnete až súhlasom: `bin/domov suhlas ovzdusie ano`.

## Postup pre agenta
- Smie: navrhnúť roly do profilu, `bin/domov modul zapni pocasie`, `bin/domov sprav 09-moduly`.
- Projekt, platobný účet ani kľúč nevytvára, nepýta, nečíta ani nevypisuje. Integráciu nepridáva.
- O súhlas `ovzdusie` sa len opýta. Odpoveď zapíše až po áno alebo nie človeka.

## Nastavenie v Redimo Domov
Roly a hranice výstrah sú rovnaké ako pri každej predpovedi ([pocasie.md](pocasie.md), [modul
Vzduch](../../jadro/moduly/vzduch/NAVOD.md)). Miestny snímač prachu `vzduch.prach_vonku` má vždy prednosť.

## Ako overíte, že to funguje
Povedzte „Dobré ráno.“, v prehľade má byť počasie. V Home Assistante má entita Google Air Quality hodnotu a v Google Cloud
Console vidíte prvé požiadavky.

## Časté chyby
- **Integrácia hlási neplatný kľúč:** v projekte nie je zapnuté rozhranie, kľúč je obmedzený na iné rozhranie, alebo chýba
  platobný účet.
- **Údaje prestali chodiť:** minula sa denná kvóta alebo rozpočet. Zvýšte ju, alebo v Home Assistante predĺžte interval obnovy.
- **Prach z internetu dom nepoužíva:** chýba súhlas `ovzdusie` alebo rola `vzduch.prach_internet`.

## Ako to odpojiť a vymazať
`bin/domov suhlas ovzdusie nie`, rolu odstráňte z profilu a spustite `bin/domov sprav 09-moduly`. V Home Assistante zmažte
integrácie Google Weather a Google Air Quality.
- **Odvolanie prístupu:** v Google Cloud Console, Prihlasovacie údaje, kľúč zmažte. Keď ho už nepotrebujete, odpojte platobný
  účet alebo zmažte celý projekt. Kópiu v trezore odstráni `domov-trezor odober GOOGLE_MAPS_KLUC`.

## Súkromie a čo odchádza von
Google dostane polohu domu, ktorú zadáte do integrácie, pri každej požiadavke, a vidí internetovú adresu domácnosti. Redimo Domov
sám nič neposiela. Prach z internetu dom použije len po súhlase `ovzdusie`. O vymazanie polohy požiadajte Google.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/google_weather/
- https://www.home-assistant.io/integrations/google_air_quality/
- https://developers.google.com/maps/documentation/weather
- https://developers.google.com/maps/documentation/air-quality

## Overené
Modul `pocasie` so skutočnou službou, obe integrácie Google a cenník: zatiaľ neoverené na zariadení.
