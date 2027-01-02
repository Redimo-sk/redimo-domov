# Spotrebiče LG

## Na čo to je
Práčky, sušičky, umývačky, chladničky, klimatizácie a vysávače LG, ktoré nastavujete v aplikácii LG ThinQ. Home Assistant ich
pozná cez integráciu LG ThinQ, ktorá ide cez cloud LG. Dom potom povie, kedy pranie skončilo. Televízory LG majú miestnu
integráciu LG webOS TV a cloud na ne netreba.

## Čo potrebujete
- Účet LG ThinQ a spotrebiče pridané v aplikácii.
- Osobný prístupový kód z portálu LG ThinQ podľa pokynov Home Assistanta.
- Internet v dome.

## Postup pre človeka
1. Vytvorte si prístupový kód na portáli LG podľa návodu integrácie LG ThinQ.
2. V Home Assistante pridajte integráciu LG ThinQ a kód vložte len do jej formulára.
3. Spotrebiče zaraďte do izieb, zapíšte roly do profilu a spustite `bin/domov sprav 09-moduly`.
4. Televízor LG pridajte integráciou LG webOS TV a potvrďte spárovanie na obrazovke televízora.

## Postup pre agenta
- Smie: navrhnúť doplnenie profilu (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- Integráciu nepridáva, účet LG ani prístupový kód nepýta.
- Rúru, varnú dosku a iný ohrev nezapína; zapnutie ohrevu vždy čaká na potvrdenie človeka
  ([README.md](README.md), Bezpečnosť vo všetkých integráciách).

## Nastavenie v Redimo Domov
- Stav práčky, sušičky a umývačky do `spotrebice.pracka`, `spotrebice.susicka` a `spotrebice.umyvacka`, vysávač do
  `spotrebice.vysavac` ([modul Spotrebiče](../../jadro/moduly/spotrebice/NAVOD.md)). Dom spotrebič nikdy nezapne ani nevypne.
- Televízor do `tv.televizory` ([modul Televízor](../../jadro/moduly/tv/NAVOD.md)).
- Prístupový kód ostáva v integrácii v Home Assistante, do profilu sa nepíše.

## Ako overíte, že to funguje
Počas prania sa opýtajte „Skončila už práčka?“. Po skončení to dom povie raz.

## Časté chyby
- **Spotrebič je nedostupný:** nejde internet alebo kód vypršal. Vytvorte nový a integráciu znova overte.
- **Stav prichádza oneskorene:** ide cez cloud LG. Ak vadí, zmerajte odber zásuvkou s meraním ([merace_energii.md](merace_energii.md)).
- **Televízor je v zozname dvakrát:** z LG ThinQ aj z webOS. Do `tv.televizory` dajte len jeden.

## Ako to odpojiť a vymazať
Vyberte spotrebiče z profilu, spustite `bin/domov sprav 09-moduly` a integráciu v Home Assistante zmažte. Prístupový kód zrušte
na portáli LG a údaje zmažte v účte LG ThinQ.

## Súkromie a čo odchádza von
Stav spotrebičov a povely idú cez cloud LG podľa jeho podmienok. Televízor cez webOS ovláda Home Assistant v domácej sieti. Dom LG
nič ďalšie neposiela.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/lg_thinq/
- https://www.home-assistant.io/integrations/webostv/

## Overené
LG ThinQ a LG webOS TV so skutočnými spotrebičmi: zatiaľ neoverené na zariadení.
