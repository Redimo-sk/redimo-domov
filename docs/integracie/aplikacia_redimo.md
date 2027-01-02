# Aplikácia Redimo Domov

## Na čo to je
Vlastná aplikácia pre telefóny a tablet na stene. Krok `15-aplikacia` spustí jej server na stroji `mozog`, dostupný len v domácej
sieti na `https://domov.local`. **Obrazovky sú hotové, telefón sa k nej zatiaľ nepripojí.** Potvrdzovanie dverí a alarmu ide
dovtedy cez aplikáciu Home Assistant ([ha_aplikacia.md](ha_aplikacia.md)).

## Čo potrebujete
- Dokončený krok `08-hlas`.
- Balík aplikácie pre Android, ktorý prinesie neskoršie vydanie.
- **Kde si vytvoríte prístup:** doma, nikde na internete. Telefón pridá jednorazová pozvánka s QR kódom z
  `bin/domov aplikacia pozvi`, tablet QR kód z `bin/domov aplikacia priprav-tablet`. Účet u Redima ani u výrobcu netreba.
- **Najmenšie oprávnenia:** každý telefón dostane vlastnú pozvánku pre jedného človeka a smie len to, čo tomu človeku dovoľuje
  formulár Členovia. Spoločný tablet ovláda len bežné zariadenia, nemení zámky, kúrenie ani budík a rozhovor nemá. Osobný účet
  sa na ňom otvorí len so súhlasom `tablet_pin`.
- **Kľúč zadávate sami:** pozvánku odfotí len človek, ktorému patrí, a nikomu ju neposiela. Prístup si telefón drží sám, do
  trezoru domácnosti nič nevkladáte.
- **Cena:** nič.

## Postup pre človeka
1. Krok prebehne sám: `bin/domov sprav 15-aplikacia`.
2. Keď príde balík pre Android, vo svojom termináli spustite `bin/domov aplikacia pozvi` a QR kód odfoťte v aplikácii.
3. Nový tablet v továrenskom stave pripravíte QR kódom z `bin/domov aplikacia priprav-tablet`, platí raz a dve hodiny.

## Postup pre agenta
- Smie: `bin/domov sprav 15-aplikacia`, `bin/domov aplikacia zariadenia`, `bin/domov aplikacia odhlas <číslo>` na želanie človeka.
- Musí urobiť človek: `bin/domov aplikacia pozvi` a `bin/domov aplikacia priprav-tablet`. Pozvánku smie vidieť len on.

## Nastavenie v Redimo Domov
Nič sa nezapisuje do profilu. Voliteľné súhlasy v téme `bin/domov suhlasy aplikacia`, napríklad `tablet_pin` a `pozadie_spravy`.
Technický popis je v [jadro/aplikacia/README.md](../../jadro/aplikacia/README.md).

## Ako overíte, že to funguje
`bin/domov over 15-aplikacia` má všade ✓. `bin/domov aplikacia zariadenia` ukáže pridané telefóny.

## Časté chyby
- **Telefón sa neprihlási:** v tejto verzii sa zatiaľ neprihlási žiadny, prihlásenie ešte preverujeme.

## Ako to odpojiť a vymazať
Stratený telefón odhlási `bin/domov aplikacia odhlas <číslo>`, bez novej pozvánky sa už nevráti. Čísla vypíše
`bin/domov aplikacia zariadenia`.
- **Odvolanie prístupu:** `bin/domov aplikacia odhlas <číslo>` platí pre telefón aj tablet. Nepoužitá pozvánka prestane platiť sama.

## Súkromie a čo odchádza von
Server beží len v domácej sieti a telefón si nové vydanie aplikácie berie len z neho, do internetu sa nepýta. Údaje sú na stroji
`mozog` a v telefóne. Osobný PIN na tablete len so súhlasom `tablet_pin`, zobudenie tabletu kamerou len so súhlasom
`tablet_zobudenie` a správy so zatvorenou aplikáciou len so súhlasom `pozadie_spravy`.

## Oficiálna dokumentácia
- [jadro/aplikacia/README.md](../../jadro/aplikacia/README.md)
- [ROZHRANIE-APP.yaml](../ROZHRANIE-APP.yaml)

## Overené
Krok `15-aplikacia` prešiel na virtuálnom počítači. Telefón s aplikáciou: zatiaľ neoverené na zariadení.
