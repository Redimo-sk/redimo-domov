# Tuya cez účet výrobcu

## Na čo to je
Zásuvky, vypínače, svetlá, hlavice, snímače a spotrebiče, ktoré nastavujete v aplikácii Smart Life alebo Tuya Smart. Home
Assistant ich ovláda cez cloud Tuya, dom ich potom pozná ako bežné zariadenia. Bez internetu nejdú. Keď chcete ovládanie bez
cloudu, pozrite [localtuya.md](localtuya.md).

## Čo potrebujete
- Účet v aplikácii Smart Life alebo Tuya Smart a v nej pridané zariadenia.
- Internet v dome.
- Zapnuté moduly, ktoré zariadenia použijú.

## Postup pre človeka
1. Skontrolujte, či zariadenie nemá miestnu cestu, napríklad Zigbee ([zigbee.md](zigbee.md)). Ide aj bez internetu a je lepšia
   voľba.
2. Inak pridajte v Home Assistante integráciu Tuya a prihláste sa podľa jeho pokynov, zvyčajne kódom z aplikácie.
3. Zariadenia zaraďte do izieb (oblastí). Dom sa do piatich minút opýta na každé nové zariadenie.
4. Čo modul potrebuje navyše, zapíšte do profilu a spustite `bin/domov sprav 09-moduly`.

**Bezpečnostné hranice:** relé Tuya, na ktorom je bojler, kotol, ohrievač, brána, zámok alebo ventil, zapíšte do
`citlive.zariadenia` v `domacnost.json`, napríklad `{"switch.kanal_1": "ohrev"}`. Dom ho potom hlasu neponúkne a zapnutie ohrevu,
otvorenie brány, odomknutie aj otvorenie vody čakajú na potvrdenie človeka. Zásuvka Tuya nie je na ohrievač ani bojler, ak jej
výrobca neuvádza taký odber.

**Odborník:** relé do krabice vypínača, rozvádzača, pohonu brány alebo kotla zapája elektrikár s oprávnením. Ponechá mechanický
vypínač alebo istič, ktorým sa zariadenie vypne aj bez siete.

## Postup pre agenta
- Smie: navrhnúť doplnenie profilu (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- Integráciu nepridáva, účet Tuya ani kód na prihlásenie nepýta.
- Zámky, brány, alarm, uzávery, kotol a ohrev neovláda ([README.md](README.md), Bezpečnosť vo všetkých integráciách).

## Nastavenie v Redimo Domov
Roly podľa modulu, napríklad `svetla.kuchyna`, `spotrebice.pracka` alebo `termostat.hlavny`
([zariadenia.md](zariadenia.md)). Prihlásenie ostáva v integrácii v Home Assistante, do profilu sa nepíše.

## Ako overíte, že to funguje
Povedzte „Zapni svetlo v kuchyni.“ Svetlo sa rozsvieti do pár sekúnd. `bin/domov over 09-moduly` nemá pri module ✗.

## Časté chyby
- **Zariadenia sú nedostupné:** nejde internet alebo vypršalo prihlásenie. V Home Assistante integráciu znova overte.
- **Povel ide s oneskorením:** ide cez cloud Tuya. Skúste [localtuya.md](localtuya.md).
- **Zariadenie v aplikácii je, v Home Assistante nie:** integrácia ho nepodporuje. Pozrite oficiálnu dokumentáciu.

## Ako to odpojiť a vymazať
Vyberte zariadenia z profilu, spustite `bin/domov sprav 09-moduly` a integráciu Tuya v Home Assistante zmažte. Prepojenie
zrušte aj v aplikácii Smart Life alebo Tuya Smart a údaje zmažte v účte.

## Súkromie a čo odchádza von
Stav zariadení a povely idú cez cloud Tuya, ktorý ich spracúva podľa svojich podmienok. Dom Tuya nič ďalšie neposiela. Účet
má mať prístup len k zariadeniam tohto domu.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/tuya/

## Overené
Integrácia Tuya so skutočným účtom a zariadeniami: zatiaľ neoverené na zariadení.
