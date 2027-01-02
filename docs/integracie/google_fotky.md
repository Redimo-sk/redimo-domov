# Google Fotky

## Na čo to je
Integrácia Google Photos v Home Assistante vie nahrať súbor do albumu, ktorý sama založí, a ukázať fotky z tohto albumu. **Redimo
Domov ju nevyužíva:** žiadny modul do Google Fotiek nič nenahráva ani z nich nečíta. Snímky kamier ostávajú doma
([kamery.md](kamery.md)). Tento návod je pre domácnosť, ktorá si ju pridá sama.

## Čo potrebujete
- Účet Google.
- **Kde si vytvoríte prístup:** vlastný projekt v Google Cloud Console (console.cloud.google.com), v ňom zapnuté Photos Library
  API, vyplnená obrazovka súhlasu OAuth a klient OAuth podľa návodu Home Assistanta.
- **Najmenšie oprávnenia:** Google od roku 2025 dovoľuje aplikáciám len pridávať fotky a čítať tie, ktoré samy nahrali. Celú vašu
  knižnicu integrácia nevidí. Viac nepovoľujte.
- **Kľúč zadávate sami:** tajomstvo klienta OAuth vložíte sami do formulára Home Assistanta. Keď si chcete nechať kópiu, tak len
  v trezore domácnosti: v konzole stroja `mozog` `domov-trezor vloz GOOGLE_OAUTH_KLIENT`.
- **Cena:** rozhranie nič nestojí. Fotky zaberajú miesto v účte Google, nad bezplatné miesto platíte Google One.

## Postup pre človeka
1. V Google Cloud Console si založte projekt, zapnite Photos Library API a vytvorte klienta OAuth podľa oficiálnej dokumentácie
   Home Assistanta nižšie.
2. V Home Assistante otvorte Nastavenia, Zariadenia a služby, Pridať integráciu, Google Photos, a prihláste sa.
3. Do Google Fotiek nahrávajte len to, čo tam naozaj chcete mať. Snímky kamier a ľudí doma tam neposielajte.

## Postup pre agenta
- Nič nenastavuje. Integráciu nepridáva a automatizáciu, ktorá by do Google Fotiek nahrávala snímky kamier alebo z domu, nenavrhne.
- Prístup, klienta OAuth ani prihlásenie nepýta, nečíta ani nevypisuje.

## Nastavenie v Redimo Domov
V Redimo Domov sa nič nenastavuje.

## Ako overíte, že to funguje
V Home Assistante je pri integrácii Google Photos album, ktorý založila. V Google Fotkách ho vidíte tiež.

## Časté chyby
- **Integrácia nevidí staré fotky:** to je zámer Googlu, aplikácie vidia len to, čo samy nahrali.
- **Po týždni prestala fungovať:** aplikácia na obrazovke súhlasu ostala v testovacom režime.

## Ako to odpojiť a vymazať
V Home Assistante zmažte integráciu Google Photos. Album a fotky zmažte v Google Fotkách.
- **Odvolanie prístupu:** na stránke myaccount.google.com, Zabezpečenie, Aplikácie tretích strán s prístupom k účtu, odoberte
  prístup svojho projektu. V Google Cloud Console zmažte klienta OAuth alebo celý projekt. Kópiu v trezore odstráni
  `domov-trezor odober GOOGLE_OAUTH_KLIENT`.

## Súkromie a čo odchádza von
Redimo Domov do Google Fotiek nič neposiela. Čo nahrá vaša vlastná automatizácia, je u Googlu podľa jeho podmienok. Súhlas v
Redimo Domov netreba, integráciu pripája len človek.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/google_photos/
- https://developers.google.com/photos

## Overené
Integrácia Google Photos so skutočným účtom: zatiaľ neoverené na zariadení.
