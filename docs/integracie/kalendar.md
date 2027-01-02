# Spoločný kalendár

## Na čo to je
Dom z kalendára povie ráno a večer vopred, čo vás čaká, a spozná voľno a dovolenku (celodenná udalosť „Voľno“ alebo
„Dovolenka“). Názvy udalostí nahlas nečíta, len upozorní na program.

## Čo potrebujete
- Kalendár pripojený v Home Assistante, napríklad miestny kalendár Home Assistanta alebo kalendár u poskytovateľa.
- Zapnutý modul `rano_vecer`.

## Postup pre človeka
1. V Home Assistante si pridajte kalendár podľa jeho pokynov.
2. Spoločné kalendáre zapíšte do profilu ako rolu `kalendar.rodina`, osobné ako `kalendar.osobne` (časť Nastavenie v Redimo Domov).
3. Spustite `bin/domov sprav 09-moduly`.

## Postup pre agenta
- Smie: navrhnúť roly do profilu a spustiť `bin/domov sprav 09-moduly`.
- Kalendár nepripája a prihlásenie k nemu nepýta. Obsah udalostí nečíta a nevypisuje.
- O súhlas `osobny_kalendar` sa len opýta.

## Nastavenie v Redimo Domov
V `roly.json`: `kalendar.rodina` a `kalendar.osobne` ([modul Ráno a večer](../../jadro/moduly/rano_vecer/NAVOD.md)). Kto je doma a
čo je v spoločnom kalendári, povie dom každému, kto sa opýta, aj návšteve.

## Ako overíte, že to funguje
Pridajte do spoločného kalendára udalosť na zajtra a povedzte „Dobrú noc.“ alebo večer počkajte na pripomenutie zajtrajška.

## Časté chyby
- **Chýbajú udalosti:** na ten deň nič nie je, alebo kalendár nie je v profile. V Home Assistante skontrolujte prihlásenie do kalendára.
- **Kalendár sa nedá prečítať:** dom to povie raz.

## Ako to odpojiť a vymazať
Rolu odstráňte z profilu (`bin/domov navrh-profilu --uprav`, potom `bin/domov prijmi-profil`) a kalendár zmažte v Home Assistante.
Udalosti zmažete v pôvodnom kalendári.

## Súkromie a čo odchádza von
Redimo Domov z kalendára nič neposiela. Kalendár u poskytovateľa synchronizuje Home Assistant podľa podmienok poskytovateľa.
Osobný kalendár člena uvidí dom v prehľade dňa len po súhlase `osobny_kalendar` a osobnom potvrdení v telefóne.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/calendar/
- https://www.home-assistant.io/integrations/local_calendar/

## Overené
Modul `rano_vecer` prešiel v Home Assistante s vymyslenými zariadeniami. Skutočný kalendár u poskytovateľa: zatiaľ neoverené na
zariadení.
