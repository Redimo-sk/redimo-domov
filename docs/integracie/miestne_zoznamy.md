# Miestny kalendár, úlohy a nákupný zoznam

## Na čo to je
Kalendár a zoznamy úloh, ktoré sú len v Home Assistante doma, bez účtu a bez internetu. Dom si sám založí zoznam **Nákup
domácnosti** (modul `nakup`) a **Pripomienky domu** (modul `pamat`). Miestny kalendár si pridáte sami a dom z neho číta program dňa
tak ako z každého kalendára ([kalendar.md](kalendar.md)).

## Čo potrebujete
- Hotové kroky `04-ha` a `07-pamat`, zapnutý modul `nakup`, pre kalendár aj modul `rano_vecer`.
- **Kde si vytvoríte prístup:** nikde mimo domu. Zoznamy a kalendár vidí ten, kto má účet v Home Assistante a právo ich vidieť
  ([CLENOVIA.md](../CLENOVIA.md)). Účet člena zakladá správca ([ha_aplikacia.md](ha_aplikacia.md)).
- **Najmenšie oprávnenia:** člen, ktorý nemá vidieť zoznam pripomienok, ho nedostane. Technik ho nevidí nikdy.
- **Kľúč zadávate sami:** žiadny kľúč netreba. Do trezoru domácnosti nič nevkladáte.
- **Cena:** nič.

## Postup pre človeka
1. Nákup: `bin/domov modul zapni nakup` a `bin/domov sprav 09-moduly`. Zoznam sa založí sám.
2. Pripomienky: zoznam založí krok `07-pamat` sám.
3. Miestny kalendár: v Home Assistante otvorte Nastavenia, Zariadenia a služby, Pridať integráciu, Local Calendar, a zadajte meno,
   napríklad Rodina. Zapíšte ho do profilu ako rolu `kalendar.rodina` a spustite `bin/domov sprav 09-moduly`.
4. Vlastné zoznamy úloh si založíte rovnako cez Local To-do. Dom ich nemení.

## Postup pre agenta
- Smie: `bin/domov modul zapni nakup`, `bin/domov sprav 07-pamat`, `bin/domov sprav 09-moduly` a navrhnúť rolu `kalendar.rodina`.
- Obsah zoznamov a udalostí nečíta, nevypisuje a nemení.

## Nastavenie v Redimo Domov
Nákup a pripomienky nemajú v profile nič ([modul Nákup](../../jadro/moduly/nakup/NAVOD.md), [modul
Pamäť](../../jadro/moduly/pamat/NAVOD.md)). Miestny kalendár je v `roly.json` ako `kalendar.rodina` alebo `kalendar.osobne`.

## Ako overíte, že to funguje
Povedzte „Pridaj mlieko na nákup.“ a v aplikácii Home Assistant pozrite zoznam Nákup domácnosti. Povedzte „Pripomeň mi zajtra o
desiatej zavolať lekárovi.“ a pozrite zoznam Pripomienky domu. Udalosť na zajtra v miestnom kalendári dom povie večer vopred.

## Časté chyby
- **„Nákupný zoznam sa mi neozýva“:** spustite `bin/domov sprav 09-moduly`, zoznam sa založí znova.
- **Dva zoznamy Nákup:** váš vlastný sa volá Nákup, domu Nákup domácnosti. Dom používa len svoj.

## Ako to odpojiť a vymazať
`bin/domov modul vypni nakup` a `bin/domov sprav 09-moduly`. Čo je na zozname, ostane v Home Assistante, zoznam zmažete v
Nastaveniach, Zariadenia a služby, Local To-do. Miestny kalendár zmažete v Local Calendar a rolu v profile.
- **Odvolanie prístupu:** komu nemajú zoznamy patriť, tomu správca odoberie právo vo formulári Členovia alebo vypne prihlásenie v
  Home Assistante.

## Súkromie a čo odchádza von
Zoznamy a kalendár sú na stroji `ha` a nič z nich neodchádza. Nákup a pripomienky sú spoločné pre celú domácnosť a dom ich
prečíta každému, kto sa opýta. Keď máte zapnutý rozhovor s účtom AI, zoznam nákupu dostane poskytovateľ len vtedy, keď sa naň
pýtate alebo doň pridávate ([ucty_ai.md](ucty_ai.md)).

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/local_calendar/
- https://www.home-assistant.io/integrations/local_todo/

## Overené
Moduly `nakup` a `pamat` prešli v testoch s vymysleným Home Assistantom. Miestny kalendár na skutočnom Home Assistante: zatiaľ
neoverené na zariadení.
