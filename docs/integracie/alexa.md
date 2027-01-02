# Alexa

## Na čo to je
Zariadenia z Home Assistanta môžete ovládať aj cez Alexu od Amazonu, v aplikácii Alexa a na reproduktoroch Echo. Spojenie ide cez
Home Assistant Cloud. Redimo Domov pritom stráži, čo Amazon dostane: zámky, brány, alarm, kamery, uzávery vody a plynu a ohrev
Alexa nikdy neuvidí, ani keď ich v Home Assistante ponúknete.

## Čo potrebujete
- Účet Amazon s aplikáciou Alexa a predplatné Home Assistant Cloud.
- **Kde si vytvoríte prístup:** účet Home Assistant Cloud si založíte v Home Assistante, Nastavenia, Home Assistant Cloud. V
  aplikácii Alexa zapnete zručnosť (skill) Home Assistant a prepojíte ju s účtom Home Assistant Cloud.
- **Najmenšie oprávnenia:** Alexa dostane len zariadenia, ktoré sú v Home Assistante ponúknuté Alexe. Ponúknite len tie, ktoré
  chcete hlasom ovládať. Nové zariadenia sa samy neponúkajú, to vypne krok `08-hlas`.
- **Kľúč zadávate sami:** heslo k účtu Home Assistant Cloud zadávate len vy, pri prihlásení v Home Assistante a v aplikácii Alexa.
  Do trezoru domácnosti nič nevkladáte a agentovi ho nedávajte.
- **Cena:** Home Assistant Cloud je mesačné predplatné podľa cenníka Nabu Casa. Zručnosť Home Assistant v Alexe je bez poplatku.

## Postup pre človeka
1. V Home Assistante si v časti Nastavenia, Home Assistant Cloud založte účet a predplatné. Zapnite Alexu.
2. V Nastaveniach, Hlasoví asistenti, Vystaviť, vyberte Alexu a nechajte v ponuke len zariadenia, ktoré chcete.
3. V aplikácii Alexa zapnite zručnosť Home Assistant, prihláste sa účtom Home Assistant Cloud a nechajte Alexu vyhľadať zariadenia.
4. Spustite `bin/domov sprav 08-hlas`. Krok z ponuky pre Alexu stiahne citlivé zariadenia a vypne ponúkanie nových.

## Postup pre agenta
- Smie: `bin/domov sprav 08-hlas` a `bin/domov over 08-hlas`.
- Účet Home Assistant Cloud, účet Amazon ani zručnosť nezakladá a heslo nepýta.
- Zámky, brány, alarm, kamery, uzávery ani ohrev Alexe neponúka a poistky nevypína ([README.md](README.md), Bezpečnosť vo všetkých
  integráciách).

## Nastavenie v Redimo Domov
Nič sa nezapisuje do profilu. Poistky kroku `08-hlas` a strážca v Home Assistante platia pre Alexu rovnako ako pre miestny hlas.
Odomknutie, otvorenie brány, vypnutie alarmu a zapnutie ohrevu cez Alexu nejdú vôbec. Požiadajte o ne hlasom domu alebo v Assist,
potvrdenie príde do telefónu ([ha_aplikacia.md](ha_aplikacia.md)).

## Ako overíte, že to funguje
Povedzte „Alexa, turn on the living room light.“ alebo povel v jazyku, ktorý má vaša Alexa nastavený. `bin/domov over 08-hlas` má
všade ✓ a v aplikácii Alexa nie je žiadny zámok, brána ani alarm.

## Časté chyby
- **Zariadenie v aplikácii Alexa chýba:** nie je ponúknuté Alexe, alebo je citlivé a dom ho stiahol. Po zmene ponuky nechajte
  Alexu zariadenia vyhľadať znova.
- **Alexa nerozumie po slovensky:** slovenčinu Alexa nepodporuje, jazyk určuje Amazon.
- **Dom hlási, že sa nové zariadenia ponúkajú samy:** spustite `bin/domov sprav 08-hlas`.

## Ako to odpojiť a vymazať
V aplikácii Alexa vypnite zručnosť Home Assistant a zabudnite jej zariadenia. V Home Assistante vypnite Alexu v časti Home Assistant
Cloud.
- **Odvolanie prístupu:** vypnutie zručnosti v aplikácii Alexa zruší jej prepojenie s účtom Home Assistant Cloud. Predplatné
  zrušíte na stránke účtu Home Assistant Cloud. Nahrávky hlasu zmažete v aplikácii Alexa v nastaveniach súkromia.

## Súkromie a čo odchádza von
Amazon dostane názvy a stav ponúknutých zariadení, a keď hovoríte Alexe, aj nahrávky a prepis vašich povelov podľa svojich
podmienok. Cez Home Assistant Cloud idú povely a stavy medzi Amazonom a vaším domom. Súhlas v Redimo Domov netreba, spojenie zapína
len človek. Citlivé zariadenia Alexa nedostane nikdy.

## Oficiálna dokumentácia
- https://www.nabucasa.com/config/amazon_alexa/
- https://www.home-assistant.io/integrations/alexa/
- https://www.home-assistant.io/voice_control/voice_remote_expose_devices/

## Overené
Poistky pre Alexu prešli v testoch s vymysleným Home Assistantom. Spojenie so skutočným účtom Amazon a názvy ponúk v aplikácii
Alexa: zatiaľ neoverené na zariadení.
