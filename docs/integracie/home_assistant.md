# Home Assistant

## Na čo to je
Home Assistant pozná a ovláda vaše zariadenia. Beží na stroji `ha`. Dom k nemu sám pridá doplnky Mosquitto (zbernica správ
zariadení, MQTT) a SSH, v kroku `08-hlas` doplnky Whisper a Piper a integráciu **Redimo Domov**, ktorá stráži práva členov,
ponúka nové zariadenia a nesie formuláre Členovia, Môj telefón na potvrdzovanie a ďalšie.

## Čo potrebujete
- Dokončený krok `03-trezor`.
- Druhý počítač alebo telefón s prehliadačom v tej istej domácej sieti.
- Telefón s aplikáciou Home Assistant pre správcu ([ha_aplikacia.md](ha_aplikacia.md)).

## Postup pre človeka
1. Adresu Home Assistanta vypíše `bin/domov over 01-stroje`. Otvorte ju v prehliadači bez čísla portu, napríklad
   `http://192.0.2.51`. Pri prvom štarte môže sťahovať aj 20 minút.
2. Vytvorte si účet správcu.
3. Kliknite vľavo dole na svoje meno, záložku Zabezpečenie, a celkom dole vytvorte dlhodobý prístupový token (Long-lived access
   token). Skopírujte ho hneď, druhý raz sa neukáže.
4. V Proxmoxe vyberte stroj `redimo-domov-mozog`, záložku Console, napíšte `domov-trezor vloz HA_TOKEN` a dvakrát vložte token.
   Na obrazovke sa nič neukáže.
5. V Proxmoxe na svojom počítači, Shell, napíšte `cd /opt/redimo-domov` a `bin/domov sprav 04-ha`.

## Postup pre agenta
- Smie: `bin/domov sprav 04-ha`, `bin/domov over 04-ha`, neskôr `bin/domov sprav 06-domacnost` a `bin/domov sprav 08-hlas`.
- Musí urobiť človek: účet správcu, token a jeho vloženie do trezora. Token agent nepýta, nečíta a nevypisuje.
- Kód 3 z kroku znamená, že sa čaká na token. Keď krok povie, že token neplatí, človek vytvorí nový.

## Nastavenie v Redimo Domov
Adresu Home Assistanta zapíše krok `06-domacnost` do profilu domácnosti sám. Izby vzniknú z oblastí Home Assistanta. Integrácia
Redimo Domov je v Home Assistante v časti Nastavenia, Zariadenia a služby, Redimo Domov, Nastaviť.

## Ako overíte, že to funguje
`bin/domov over 04-ha` má všade ✓. V Home Assistante vidíte v časti Nastavenia, Doplnky aj Mosquitto a SSH. Po kroku `08-hlas`
je v časti Nastavenia, Zariadenia a služby aj Redimo Domov.

## Časté chyby
- **Home Assistant ešte štartuje alebo nemá adresu:** počkajte a zopakujte `bin/domov over 01-stroje`.
- **Token neplatí:** vytvorte nový a vložte ho znova príkazom `domov-trezor vloz HA_TOKEN`.
- **Adresa sa zmenila:** router ju pridelil inú. Rezervujte ju v routeri a spustite `bin/domov sprav 06-domacnost`, potom
  `bin/domov prijmi-profil`, `bin/domov sprav 08-hlas` a `bin/domov sprav 09-moduly`.

## Ako to odpojiť a vymazať
Home Assistant je základ domu, odpojiť ho nejde. Token zneplatníte v Home Assistante na tej istej záložke Zabezpečenie. Potom
vytvorte nový a vložte ho do trezora, inak dom prestane fungovať.

## Súkromie a čo odchádza von
Dom do Home Assistanta nič von neposiela. Home Assistant sám pri inštalácii a aktualizácii sťahuje súbory a doplnky zo serverov
svojich vývojárov. Čo posielajú integrácie zariadení, ktoré si pridáte, určuje každá z nich ([zariadenia.md](zariadenia.md)).

## Oficiálna dokumentácia
- https://www.home-assistant.io/docs/
- https://www.home-assistant.io/docs/authentication/#your-account-profile
- https://www.home-assistant.io/integrations/mqtt/

## Overené
Krok `04-ha` prešiel na virtuálnom počítači s Proxmoxom a Home Assistant OS 18.4 (súbor overený 23. 12. 2026 podľa
`instalacia/stiahnutia.json`). Názvy ponúk Home Assistanta v slovenčine a postup tokenu na skutočnom zariadení: zatiaľ neoverené
na zariadení.
