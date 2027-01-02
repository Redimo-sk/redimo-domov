# SmartThings

## Na čo to je
SmartThings je cloud Samsungu. Cez neho Home Assistant ovláda televízory, práčky, sušičky, chladničky a iné zariadenia Samsung a
ďalších značiek. Dom ich potom pozná ako bežné zariadenia, napríklad v moduloch `tv` a `spotrebice`. Bez internetu nejde.

## Čo potrebujete
- Účet Samsung a zariadenia pridané v aplikácii SmartThings.
- Internet v dome.
- Zapnuté moduly, ktoré zariadenia použijú.

## Postup pre človeka
1. Skontrolujte, či zariadenie nemá miestnu integráciu v Home Assistante, napríklad televízor Samsung. Tá ide aj bez internetu a je
   lepšia voľba.
2. Inak pridajte v Home Assistante integráciu SmartThings a prihláste sa účtom Samsung podľa pokynov Home Assistanta.
3. Zariadenia zaraďte do izieb (oblastí), zapíšte do profilu a spustite `bin/domov sprav 09-moduly`.

## Postup pre agenta
- Smie: navrhnúť doplnenie profilu (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- Integráciu nepridáva, účet Samsung a jeho prihlásenie nepýta.
- Rúru, sporák a iný ohrev zo SmartThings nezapína; zapnutie ohrevu vždy čaká na potvrdenie človeka
  ([README.md](README.md), Bezpečnosť vo všetkých integráciách).

## Nastavenie v Redimo Domov
Televízor do `tv.televizory` ([modul Televízor](../../jadro/moduly/tv/NAVOD.md)), spotrebiče podľa
[modulu Spotrebiče](../../jadro/moduly/spotrebice/NAVOD.md). Prihlásenie ostáva v integrácii v Home Assistante, do profilu sa
nepíše.

## Ako overíte, že to funguje
Pri televízore povedzte „Čo beží v televízore?“. Pri práčke sa opýtajte „Skončila už práčka?“.

## Časté chyby
- **Zariadenia sú nedostupné:** nejde internet alebo vypršalo prihlásenie. V Home Assistante integráciu znova overte.
- **Stav prichádza oneskorene:** údaje idú cez cloud Samsungu. Pri televízore skúste miestnu integráciu.
- **Televízor je v zozname dvakrát:** zo SmartThings aj z miestnej integrácie. Do `tv.televizory` dajte len jeden.

## Ako to odpojiť a vymazať
Vyberte zariadenia z profilu, spustite `bin/domov sprav 09-moduly` a integráciu SmartThings v Home Assistante zmažte. Prístup pre
Home Assistant zrušte aj v účte Samsung.

## Súkromie a čo odchádza von
Stav zariadení a povely idú cez cloud Samsungu, ktorý ich spracúva podľa svojich podmienok. Dom Samsungu nič ďalšie neposiela.
Súhlas `tv_pozeranie` dovolí domu rozlíšiť prestávku pri filme; ten stav ostáva doma bez názvu filmu.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/smartthings/
- https://www.home-assistant.io/integrations/samsungtv/

## Overené
Integrácia SmartThings so skutočným účtom a zariadeniami: zatiaľ neoverené na zariadení.
