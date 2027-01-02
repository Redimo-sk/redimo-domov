# Tlačiareň cez IPP

## Na čo to je
Sieťová tlačiareň, ktorá vie protokol IPP (väčšina tlačiarní na Wi-Fi a s káblom). Home Assistant z nej číta stav a hladinu
atramentu alebo tonera, bez ovládača a bez účtu výrobcu. Dom tlačiareň len pozná: keď dlho nie je dostupná, povie to dohľad.
Tlačiť z domu sa zatiaľ nedá.

## Čo potrebujete
- Tlačiareň v domácej sieti so zapnutým IPP a pevnou adresou v smerovači.

## Postup pre človeka
1. Nastavte tlačiarni v smerovači pevnú adresu.
2. Home Assistant tlačiareň zvyčajne nájde sám. Inak pridajte integráciu Internet Printing Protocol (IPP) a zadajte adresu,
   napríklad `192.0.2.70`, port 631.
3. Zaraďte ju do izby. Ak ju bežne vypínate, zapíšte ju do `dom.nehlasit`, aby jej výpadky dohľad nehlásil, a spustite
   `bin/domov sprav 09-moduly`.

## Postup pre agenta
- Smie: navrhnúť zápis do `dom.nehlasit` (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- Integráciu nepridáva a do tlačiarne nič neposiela.

## Nastavenie v Redimo Domov
Do profilu nepatrí nič, len prípadne `dom.nehlasit` ([modul Dohľad](../../jadro/moduly/dohlad/NAVOD.md)). Hladiny atramentu
vidíte v Home Assistante na stránke tlačiarne.

## Ako overíte, že to funguje
V Home Assistante má tlačiareň stav (nečinná, tlačí) a hladiny náplní.

## Časté chyby
- **Tlačiareň je nedostupná:** spí alebo je vypnutá. Po zobudení sa vráti sama.
- **Integrácia hlási chybu certifikátu:** vypnite v jej nastavení overenie certifikátu, tlačiareň má vlastný.
- **Dohľad hlási, že často vypadáva:** zapíšte ju do `dom.nehlasit`.

## Ako to odpojiť a vymazať
Vyberte ju z profilu, spustite `bin/domov sprav 09-moduly` a integráciu v Home Assistante zmažte.

## Súkromie a čo odchádza von
Nič. Home Assistant číta len stav a náplne v domácej sieti, nie obsah tlače. Tlačiareň sama môže komunikovať s výrobcom podľa jeho
podmienok.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/ipp/

## Overené
Integrácia so skutočnou tlačiarňou: zatiaľ neoverené na zariadení.
