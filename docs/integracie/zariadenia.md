# Zariadenia v Home Assistante

## Na čo to je
Svetlá, termostaty, snímače vody, dymu a okien, zásuvky s meraním, ventily závlahy, reproduktory, televízory, spotrebiče,
zámky a brány. Dom ich nepripája sám: pridáte ich v Home Assistante jeho integráciou a dom ich potom nájde, ponúkne a moduly
ich používajú.

## Čo potrebujete
- Zariadenie, ktoré Home Assistant podporuje. Značku a model nájdete v zozname na home-assistant.io/integrations.
- Pri zariadeniach Zigbee USB prijímač, ktorý Home Assistant podporuje.
- Pri niektorých zariadeniach účet u výrobcu.

## Postup pre človeka
1. V Home Assistante otvorte Nastavenia, Zariadenia a služby, Pridať integráciu, a postupujte podľa jeho pokynov pre vašu značku.
2. Zaraďte zariadenie do izby (oblasti).
3. Do piatich minút sa vás aplikácia Home Assistant opýta, v ktorej miestnosti je, napríklad „Pribudlo: svetlo Lampa. V ktorej
   miestnosti je?“. Ťuknite na miestnosť. Hlas ho pozná hneď, moduly do minúty.
4. Čo modul potrebuje vedieť navyše, napríklad ktorý termostat je hlavný, povie kontrola `bin/domov over 09-moduly`. Doplníte to
   do profilu (časť Nastavenie v Redimo Domov).

## Postup pre agenta
- Smie: prečítať zariadenia ([NAVOD-AGENT.md](../NAVOD-AGENT.md), Označenia zariadení), pripraviť návrh profilu
  (`bin/domov navrh-profilu` alebo `bin/domov navrh-profilu --uprav`), spustiť `bin/domov sprav 08-hlas` a `bin/domov sprav 09-moduly`.
- Musí potvrdiť človek: pridanie zariadenia a prihlásenie k účtu výrobcu, návrh profilu, čo je na neznámych vypínačoch a či smie
  hlas požiadať o zámok, bránu alebo alarm.
- Zámky, brány, alarm, kamery, uzávery a kotol agent ani zmena od neho nikdy neovládajú.

## Nastavenie v Redimo Domov
- Izby sú v `miestnosti.json`, úlohy zariadení v `roly.json` profilu domácnosti, napríklad
  `"termostat.hlavny": "climate.vzor_termostat_hlavny"` vo vymyslenej domácnosti `domacnost-vzor/`. Všetky roly modulu sú v jeho
  návode `jadro/moduly/<modul>/NAVOD.md`.
- Citlivé zariadenia sú v `domacnost.json`, časť `citlive`: `zamky`, `brany`, `alarm`, `kamery`, `ventily`, `ohrev`. Bez jasného
  áno ostávajú `false` a hlas ich neovládne.
- Modul zapne `bin/domov modul zapni svetla` a vypne `bin/domov modul vypni svetla`, potom `bin/domov sprav 09-moduly`.

## Ako overíte, že to funguje
Povedzte alebo napíšte „Zhasni v kuchyni.“ alebo „Aká je teplota v obývačke?“. `bin/domov over 09-moduly` nemá pri module ✗.

## Časté chyby
- **Dom povie, že zariadenie nereaguje:** povel odišiel, ale zariadenie sa nezmenilo. Skontrolujte prúd, batériu a vypínač na stene.
- **Vypínač s menom „Kanál 1“ hlas neovláda:** dom nevie, čo na ňom je. Odpovedzte na otázku v aplikácii alebo ho zapíšte do profilu.
- **Modulu chýba zariadenie:** doplňte rolu do profilu, alebo modul vypnite.

## Ako to odpojiť a vymazať
V Home Assistante zmažte zariadenie alebo celú integráciu. Na otázku nového zariadenia môžete zvoliť Nepoužívať. Rolu v profile
odstráňte cez `bin/domov navrh-profilu --uprav` a `bin/domov prijmi-profil`. Údaje u výrobcu zmažete v jeho účte.

## Súkromie a čo odchádza von
Dom o zariadeniach nič von neposiela. Zariadenia ovládané cez účet výrobcu mu posielajú svoj stav podľa jeho podmienok, to určuje
integrácia Home Assistanta, nie Redimo Domov. Miestne zariadenia (napríklad Zigbee) fungujú bez internetu.

**Bezpečnosť:** odomknutie, otvorenie brány, vypnutie alarmu, otvorenie vody a zapnutie ohrevu vždy čaká na potvrdenie človeka v
telefóne. Pri úniku plynu dom sám nič nespína, ani uzáver, ani svetlá. Dvere sa zvnútra musia dať vždy otvoriť mechanicky.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/
- https://www.home-assistant.io/docs/organizing/areas/
- https://www.home-assistant.io/integrations/zha/

## Overené
Moduly prešli v Home Assistante s vymyslenými zariadeniami ([NAVOD-AGENT.md](../NAVOD-AGENT.md), tabuľka modulov). Postup
pridania konkrétnej značky a zariadenia Zigbee: zatiaľ neoverené na zariadení.
