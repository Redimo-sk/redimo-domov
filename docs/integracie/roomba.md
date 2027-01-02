# Roboty Roomba

## Na čo to je
Vysávače iRobot Roomba a mopy Braava ovláda Home Assistant priamo v domácej sieti. Dom ich potom pošle upratovať, zastaví ich,
vráti na nabíjačku a povie, keď majú plný kôš alebo poruchu.

## Čo potrebujete
- Robota Roomba alebo Braava pripojeného k Wi-Fi cez aplikáciu iRobot Home.
- Heslo robota, ktoré Home Assistant pri pridaní získa sám podľa pokynov na obrazovke.
- Pevnú adresu robota v smerovači.

## Postup pre človeka
1. Nastavte robotovi v smerovači pevnú adresu.
2. V Home Assistante pridajte integráciu iRobot Roomba and Braava. Keď o to požiada, podržte na robotovi tlačidlo Domov, kým
   nezapípa.
3. Robota zaraďte do izby, zapíšte ho do profilu a zapnite modul: `bin/domov modul zapni spotrebice` a
   `bin/domov sprav 09-moduly`.

## Postup pre agenta
- Smie: navrhnúť roly do profilu (`bin/domov navrh-profilu`), na želanie človeka `bin/domov modul zapni spotrebice` a
  `bin/domov sprav 09-moduly`.
- Integráciu nepridáva a heslo robota nepýta ani nečíta.

## Nastavenie v Redimo Domov
Robot do `spotrebice.vysavac`, snímač plného koša do `spotrebice.vysavac_kos`
([modul Spotrebiče](../../jadro/moduly/spotrebice/NAVOD.md)). Upratovanie, keď nikto nie je doma, je na začiatku vypnuté a
dom ho pustí, len keď o každom z domu vie, či je preč.

## Ako overíte, že to funguje
Povedzte „Povysávaj.“ a potom „Vysávač domov.“ Robot vyrazí a vráti sa na nabíjačku.

## Časté chyby
- **Integrácia robota nenájde:** robot spí alebo je v inej podsieti. Zobuďte ho a zadajte jeho adresu ručne.
- **Robot po chvíli stratí spojenie:** aplikácia iRobot Home a Home Assistant sa naňho pripájajú naraz. Aplikáciu zatvorte.
- **Dnes neupratal:** opýtajte sa „Prečo dnes vysávač neupratal?“, dom povie dôvod.

## Ako to odpojiť a vymazať
Vyberte robota z profilu, spustite `bin/domov sprav 09-moduly` a integráciu v Home Assistante zmažte. Mapy a históriu zmažete v
aplikácii iRobot Home.

## Súkromie a čo odchádza von
Povely a stav idú v domácej sieti. Robot sám komunikuje s cloudom iRobot podľa jeho podmienok; modely s kamerou a mapou tam môžu
posielať mapu bytu a snímky prekážok. Dom iRobot nič neposiela.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/roomba/

## Overené
Integrácia so skutočným robotom: zatiaľ neoverené na zariadení.
