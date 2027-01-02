# Podpora Redimo (kanál)

## Na čo to je
Kanál spojí domácnosť s podporou Redimo. Otázku pripraví dom alebo agent, vy ju pred odoslaním vidíte a schválite. **V tejto verzii
ešte nebeží**, čaká na kľúč Redima vo vydaní. Nechajte ho vypnutý.

## Čo potrebujete
- Súhlas `kanal`. Na začiatku je vypnutý.
- Účet Redimo ID a kód domácnosti od Redima.

## Postup pre človeka
1. Kým kanál nebeží, nerobte nič. Keď ho `bin/domov dalsi` ponúka a nechcete ho, `bin/domov suhlas kanal nie`.
2. Keď bude bežať: `bin/domov suhlas kanal ano`, potom pošlite Redimu výstup `bin/domov kanal-registracia` (sú v ňom len verejné
   kľúče) a kód, ktorý dostanete, zadajte `bin/domov kanal-kod dom-…`.
3. Otázku pripravíte `bin/domov podpora opytaj` a schválite `bin/domov kanal schval <id>`.

## Postup pre agenta
- Smie: `bin/domov kanal stav`, `bin/domov kanal navrhy`, `bin/domov kanal ukaz <id>`, `bin/domov podpora` a pripraviť otázku
  zo súboru `bin/domov podpora opytaj --subor <JSON>`.
- Musí urobiť človek: súhlas a každé `bin/domov kanal schval <id>` vo svojom termináli.

## Nastavenie v Redimo Domov
V profile modul a súhlas `kanal`. Podrobnosti v [KANAL.md](../KANAL.md).

## Ako overíte, že to funguje
`bin/domov kanal stav` ukáže rad správ. V tejto verzii povie, že kanál nebeží.

## Časté chyby
- **`bin/domov dalsi` ukazuje kanál a nechcete ho:** `bin/domov modul vypni kanal`; s vypnutým modulom krok prejde.

## Ako to odpojiť a vymazať
`bin/domov suhlas kanal nie` zastaví kanál hneď. O vymazanie toho, čo Redimo už dostalo, požiadajte cez https://redimo.sk/kontakt/.

## Súkromie a čo odchádza von
Redimo dostane schválenú otázku, číslo verzie, dotknutú časť, čo ste už skúsili, záznam o chybe bez osobných údajov a internetovú
adresu, z ktorej sa pripájate ([README.md](../../README.md), Súkromie).

## Oficiálna dokumentácia
- [KANAL.md](../KANAL.md)
- [KANAL-PROTOKOL.md](../KANAL-PROTOKOL.md)

## Overené
Napísaný, v tejto verzii nebeží: zatiaľ neoverené na zariadení.
