# Google Asistent a Google Home

## Na čo to je
Zariadenia z Home Assistanta môžete ovládať aj cez Google Asistenta, v aplikácii Google Home a na reproduktoroch Google. Spojenie
ide cez Home Assistant Cloud. Redimo Domov pritom stráži, čo Google dostane: zámky, brány, alarm, kamery, uzávery vody a plynu a
ohrev Google nikdy neuvidí, ani keď ich v Home Assistante ponúknete. Reproduktory Google ako výstup pre hlásenia a hudbu opisuje
[google_cast.md](google_cast.md).

## Čo potrebujete
- Účet Google s aplikáciou Google Home a predplatné Home Assistant Cloud.
- **Kde si vytvoríte prístup:** účet Home Assistant Cloud si založíte v Home Assistante, Nastavenia, Home Assistant Cloud. Spojenie
  s Googlom zapnete v aplikácii Google Home, Pridať, Funguje s Googlom, Home Assistant Cloud by Nabu Casa, a prihlásite sa účtom
  Home Assistant Cloud.
- **Najmenšie oprávnenia:** Google dostane len zariadenia, ktoré sú v Home Assistante ponúknuté Google Asistentovi. Ponúknite len
  tie, ktoré chcete hlasom ovládať. Nové zariadenia sa samy neponúkajú, to vypne krok `08-hlas`.
- **Kľúč zadávate sami:** heslo k účtu Home Assistant Cloud zadávate len vy, pri prihlásení v Home Assistante a v aplikácii Google
  Home. Do trezoru domácnosti nič nevkladáte a agentovi ho nedávajte.
- **Cena:** Home Assistant Cloud je mesačné predplatné podľa cenníka Nabu Casa. Google za spojenie nič neúčtuje.

## Postup pre človeka
1. V Home Assistante si v časti Nastavenia, Home Assistant Cloud založte účet a predplatné. Zapnite Google Asistenta.
2. V Nastaveniach, Hlasoví asistenti, Vystaviť, vyberte Google Asistenta a nechajte v ponuke len zariadenia, ktoré chcete.
3. V aplikácii Google Home pridajte Home Assistant Cloud by Nabu Casa a prihláste sa. Zariadenia priraďte k izbám.
4. Spustite `bin/domov sprav 08-hlas`. Krok z ponuky pre Google stiahne citlivé zariadenia a vypne ponúkanie nových.

## Postup pre agenta
- Smie: `bin/domov sprav 08-hlas` a `bin/domov over 08-hlas`.
- Účet Home Assistant Cloud ani spojenie s Googlom nezakladá a heslo nepýta.
- Zámky, brány, alarm, kamery, uzávery ani ohrev Googlu neponúka a poistky nevypína ([README.md](README.md), Bezpečnosť vo
  všetkých integráciách).

## Nastavenie v Redimo Domov
Nič sa nezapisuje do profilu. Poistky kroku `08-hlas` a strážca v Home Assistante platia pre Google Asistenta rovnako ako pre
miestny hlas. Odomknutie, otvorenie brány, vypnutie alarmu a zapnutie ohrevu cez Google nejdú vôbec. Požiadajte o ne hlasom
domu alebo v Assist, potvrdenie príde do telefónu ([ha_aplikacia.md](ha_aplikacia.md)).

## Ako overíte, že to funguje
Povedzte reproduktoru Google „Hey Google, zapni svetlo v obývačke.“ `bin/domov over 08-hlas` má všade ✓ a v aplikácii Google Home
nie je žiadny zámok, brána ani alarm.

## Časté chyby
- **Zariadenie v Google Home chýba:** nie je ponúknuté Google Asistentovi, alebo je citlivé a dom ho stiahol. Po zmene ponuky
  povedzte „Hey Google, synchronizuj moje zariadenia.“
- **Google nerozumie slovenskému povelu:** jazyk Google Asistenta určuje Google, nie dom.
- **Dom hlási, že sa nové zariadenia ponúkajú samy:** spustite `bin/domov sprav 08-hlas`.

## Ako to odpojiť a vymazať
V aplikácii Google Home odpojte Home Assistant Cloud. V Home Assistante vypnite Google Asistenta v časti Home Assistant Cloud.
- **Odvolanie prístupu:** v aplikácii Google Home pri Home Assistant Cloud zvoľte Odpojiť. Predplatné zrušíte na stránke účtu Home
  Assistant Cloud. Keď meníte heslo účtu Home Assistant Cloud, Google sa musí prihlásiť znova.

## Súkromie a čo odchádza von
Google dostane názvy a stav ponúknutých zariadení a izieb, a keď hovoríte Google Asistentovi, aj vaše povely podľa svojich
podmienok. Cez Home Assistant Cloud idú povely a stavy medzi Googlom a vaším domom. Súhlas v Redimo Domov netreba, spojenie
zapína len človek. Citlivé zariadenia Google nedostane nikdy.

## Oficiálna dokumentácia
- https://www.nabucasa.com/config/google_assistant/
- https://www.home-assistant.io/integrations/google_assistant/
- https://www.home-assistant.io/voice_control/voice_remote_expose_devices/

## Overené
Poistky pre Google Asistenta prešli v testoch s vymysleným Home Assistantom. Spojenie so skutočným účtom Google a názvy ponúk v
aplikácii Google Home: zatiaľ neoverené na zariadení.
