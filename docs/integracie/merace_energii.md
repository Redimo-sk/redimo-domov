# Merače energií

## Na čo to je
Spotreba elektriny, vody a plynu. Zásuvky s meraním povedia, kedy práčka skončila. Merač celého domu v rozvádzači alebo snímač
na elektromere, vodomere či plynomere ukáže spotrebu v časti Energia v Home Assistante. Dom podľa nich upozorní na vodu, ktorá
tečie v prázdnom dome, a na neobvyklú nočnú spotrebu elektriny. Stavy meračov, ktoré odčítate ručne, zapisujete v aplikácii domu
([MERACE.md](../MERACE.md)).

## Čo potrebujete
- Podľa toho, čo chcete merať: zásuvku s meraním (Zigbee alebo Wi-Fi), merač do rozvádzača (napríklad Shelly EM alebo Pro 3EM),
  snímač impulzov alebo optickú čítačku na elektromer, vodomer s výstupom alebo snímač na vodomer, snímač impulzov na plynomer.
- Integráciu zariadenia v Home Assistante.

## Postup pre človeka
1. Zásuvku s meraním pridajte v Home Assistante a spotrebič do nej zapojte. Musí uniesť jeho odber.
2. Merač do rozvádzača a snímače na meračoch nechajte osadiť odborníkovi (nižšie).
3. Elektromer domu zapíšte do roly `spotreba.elektromer` v kWh, vodomer do `spotreba.vodomer`, odber práčky do `spotrebice.pracka`.
4. Spustite `bin/domov sprav 09-moduly` a v Home Assistante v časti Energia pridajte merače.

**Bezpečnostné hranice:** fakturačný elektromer, vodomer a plynomer patria distribučnej spoločnosti. Nič na nich neotvárajte, neporušte plombu
ani nepripájajte nič k ich vnútru; povolené je len čítanie zvonka (optická čítačka, impulzný výstup, ktorý merač na to má, snímač
magnetu). Zásuvka s meraním nie je na ohrievač, bojler ani iný veľký odber, ak to výrobca neuvádza. Dom spotrebič podľa merania
nikdy nevypne ani nezapne. Uzáver vody pri tečení zatvorí len po stlačení tlačidla, alebo sám pri vode na zemi, keď to správca
povolil; pri plyne dom nič nespína.

**Odborník:** merač do rozvádzača osadí elektrikár s oprávnením, s vlastným istením a bez zásahu do zapečatenej časti. Snímač na
vodomer alebo uzáver vody osadí inštalatér. Na plynomer smie siahnuť len osoba s oprávnením na plynové zariadenia; snímač zvonka
nasaďte len podľa návodu výrobcu plynomera.

## Postup pre agenta
- Smie: navrhnúť roly do profilu (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- Merače nepridáva a párovanie nespúšťa. Stav merača v aplikácii za človeka nezapisuje.
- Zámky, brány, alarm, uzávery, kotol a ohrev neovláda ([README.md](README.md), Bezpečnosť vo všetkých integráciách).

## Nastavenie v Redimo Domov
`spotreba.elektromer` a `spotreba.vodomer` ([modul Dohľad](../../jadro/moduly/dohlad/NAVOD.md)), `voda.uzaver` pre uzáver vody,
`spotrebice.pracka`, `spotrebice.susicka` a `spotrebice.umyvacka` ([modul Spotrebiče](../../jadro/moduly/spotrebice/NAVOD.md)).
Vodomer s druhom voda nájde dom sám.

## Ako overíte, že to funguje
Pustite vodu a v Home Assistante sa zvýši spotreba vody. Počas prania sa opýtajte „Skončila už práčka?“.

## Časté chyby
- **Spotreba je v Energii desaťnásobná:** merač posiela Wh, nie kWh, alebo má zlý násobok impulzov. Opravte jednotku.
- **Práčka „skončila“ uprostred prania:** prestávka bola dlhšia než nastavené minúty pokoja. Pridajte ich na stránke Domov.
- **Nočná spotreba sa nehlási:** dohľad sa prvé dva týždne učí a mlčí.

## Ako to odpojiť a vymazať
Vyberte roly z profilu, spustite `bin/domov sprav 09-moduly` a merače v Home Assistante zmažte. Merač v rozvádzači nechajte
odpojiť odborníka. Ručné odpočty v aplikácii ostávajú v jej histórii ([MERACE.md](../MERACE.md)).

## Súkromie a čo odchádza von
Dom nič neposiela, spotreba ostáva v Home Assistante a ručné odpočty v aplikácii domu. Priebeh spotreby prezrádza, kedy ste doma a kedy
spíte; merače s cloudom výrobcu ho posielajú výrobcovi podľa jeho podmienok, miestne (Zigbee, Shelly v domácej sieti) nie.

## Oficiálna dokumentácia
- https://www.home-assistant.io/docs/energy/
- https://www.home-assistant.io/integrations/shelly/

## Overené
Modul dohľad s vymyslenými zariadeniami; spotreba vody a elektriny ešte nie ([NAVOD-AGENT.md](../NAVOD-AGENT.md), tabuľka
modulov). So skutočnými meračmi: zatiaľ neoverené na zariadení.
