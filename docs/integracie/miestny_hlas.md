# Miestny prepis a hlas (Whisper a Piper)

## Na čo to je
Dva doplnky Home Assistanta. Whisper prepíše povel na text, Piper prečíta odpoveď slovenským hlasom. Oba bežia na stroji `ha`
bez internetu a bez účtu AI. Prepis si pomýli asi každé desiate slovo, písané povely fungujú vždy.

## Čo potrebujete
- Dokončený krok `06-domacnost`.
- Na stroji `ha` asi 1,2 GB pamäte navyše ([POZIADAVKY.md](../POZIADAVKY.md)).

## Postup pre človeka
Nič neinštalujete ručne. Krok `08-hlas` doplnky nainštaluje a nastaví sám: `bin/domov sprav 08-hlas`. Home Assistant sa pri tom
reštartuje.

## Postup pre agenta
- Smie: `bin/domov sprav 08-hlas` a `bin/domov over 08-hlas`.
- Doplnky neinštaluje ani nemení ručne v Home Assistante. Vlastné voľby človeka v nich nechá.
- Musí urobiť človek: nič, len povie alebo napíše skúšobnú vetu.

## Nastavenie v Redimo Domov
Nič sa nezapisuje. Dom nastaví Whisper na slovenčinu a Piper na hlas `sk_SK-lili-medium`. Prirodzený hlas účtu AI je osobitná
voľba so súhlasom `prirodzeny_hlas` ([ucty_ai.md](ucty_ai.md)).

## Ako overíte, že to funguje
V aplikácii Home Assistant otvorte Assist a povedzte „zapni svetlo v obývačke“. Dom vetu prepíše a odpovie hlasom. Modul
`samokontrola` to potom skúša sám.

## Časté chyby
- **„Miestny hlas nejde ani po reštarte“:** v Home Assistante otvorte Nastavenia, Doplnky, Piper a pozrite jeho záznam. Pri
  prepise je to doplnok Whisper ([modul Samokontrola](../../jadro/moduly/samokontrola/NAVOD.md)).
- **Málo pamäte na stroji `ha`:** pri malom počítači vynechajte kamery.

## Ako to odpojiť a vymazať
Doplnky sú súčasť hlasu domu, vypnúť ich samostatne nejde. Keď ich v Home Assistante zastavíte, hlasové povely prestanú
fungovať a `bin/domov sprav 08-hlas` ich zapne znova.

## Súkromie a čo odchádza von
Nič. Zvuk aj text ostávajú na stroji `ha`. Pri inštalácii sa doplnky a model reči stiahnu z internetu.

## Oficiálna dokumentácia
- https://github.com/home-assistant/addons/tree/master/whisper
- https://github.com/home-assistant/addons/tree/master/piper

## Overené
Krok `08-hlas` s oboma doplnkami prešiel na virtuálnom počítači s Proxmoxom. Rozpoznávanie reči na bežnom počítači:
zatiaľ neoverené na zariadení.
