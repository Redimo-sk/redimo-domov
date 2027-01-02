# Čas cesty cez Google a Waze

## Na čo to je
Integrácie Google Maps Travel Time a Waze Travel Time v Home Assistante ukazujú, ako dlho práve trvá cesta medzi dvoma miestami,
napríklad z domu do práce. **Moduly Redimo Domov ich nevyužívajú.** Integrácia Redimo Domov ich však berie ako osobný údaj: vidí ich
len člen, ktorý smie vidieť, kde sú ľudia, a agent domácnosti ich nedostane.

## Čo potrebujete
- Pri Waze nič, ani účet.
- **Kde si vytvoríte prístup:** pri Google vlastný projekt v Google Cloud Console (console.cloud.google.com), v ňom zapnuté Routes
  API a kľúč API. Waze žiadny prístup nepotrebuje.
- **Najmenšie oprávnenia:** kľúč Google obmedzte len na Routes API. Ako začiatok a cieľ cesty zadajte len pevné miesta, napríklad
  zónu domova a adresu práce, nikdy polohu osoby alebo telefónu.
- **Kľúč zadávate sami:** kľúč Google vložíte sami do formulára Home Assistanta. Keď si chcete nechať kópiu, tak len v trezore
  domácnosti: v konzole stroja `mozog` `domov-trezor vloz GOOGLE_MAPS_KLUC`.
- **Cena:** Waze nič nestojí. Routes API je platené podľa počtu požiadaviek a potrebuje platobný účet, Google každý mesiac časť
  požiadaviek neúčtuje. Nastavte si rozpočet s upozornením a kvótu.

## Postup pre človeka
1. Waze: v Home Assistante otvorte Nastavenia, Zariadenia a služby, Pridať integráciu, Waze Travel Time, a zadajte začiatok,
   cieľ a oblasť.
2. Google: v Google Cloud Console si založte projekt, pripojte platobný účet, zapnite Routes API a vytvorte kľúč obmedzený na
   toto rozhranie. Potom v Home Assistante pridajte integráciu Google Maps Travel Time a vložte kľúč.
3. Začiatok a cieľ zadajte ako adresu alebo zónu, nie ako osobu.

## Postup pre agenta
- Nič nenastavuje. Integráciu nepridáva a osobu alebo telefón ako začiatok či cieľ cesty nenavrhne.
- Kľúč nepýta, nečíta ani nevypisuje.

## Nastavenie v Redimo Domov
V Redimo Domov sa nič nenastavuje. Kto senzor času cesty uvidí, určuje právo vidieť ľudí vo formulári Členovia
([CLENOVIA.md](../CLENOVIA.md)).

## Ako overíte, že to funguje
V Home Assistante má senzor času cesty hodnotu v minútach, ktorá sa mení podľa dopravy.

## Časté chyby
- **Google hlási neplatný kľúč:** nie je zapnuté Routes API alebo chýba platobný účet.
- **Waze nevracia trasu:** začiatok a cieľ nie sú v zvolenej oblasti.

## Ako to odpojiť a vymazať
V Home Assistante zmažte integráciu. História senzora sa zmaže spolu s ňou podľa nastavenia histórie Home Assistanta.
- **Odvolanie prístupu:** pri Google v Google Cloud Console, Prihlasovacie údaje, kľúč zmažte, prípadne celý projekt. Kópiu v
  trezore odstráni `domov-trezor odober GOOGLE_MAPS_KLUC`. Pri Waze nie je čo odvolať.

## Súkromie a čo odchádza von
Google alebo Waze dostane pri každej požiadavke začiatok a cieľ cesty a vidí internetovú adresu domácnosti. Z nich sa dá odhadnúť
adresa domu a práce. Poloha osoby odchádza, len ak by ste ju zadali ako začiatok, a to tento návod nedovoľuje. Súhlas v Redimo
Domov netreba, integráciu pripája len človek.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/google_travel_time/
- https://www.home-assistant.io/integrations/waze_travel_time/
- https://developers.google.com/maps/documentation/routes

## Overené
Obe integrácie so skutočnou trasou a cenník Google: zatiaľ neoverené na zariadení.
