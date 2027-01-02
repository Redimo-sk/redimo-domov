# YouTube

## Na čo to je
Integrácia YouTube v Home Assistante ukazuje najnovšie video a počet odberateľov kanálov, ktoré si vyberiete. **Redimo Domov ju
nevyužíva:** žiadny modul z nej nečíta a dom podľa nej nič nespúšťa. Aplikáciu YouTube na televízore ovládate ako každú inú
aplikáciu televízora ([android_tv_remote.md](android_tv_remote.md)), na to táto integrácia netreba.

## Čo potrebujete
- Účet Google.
- **Kde si vytvoríte prístup:** vlastný projekt v Google Cloud Console (console.cloud.google.com), v ňom zapnuté YouTube Data API
  v3, vyplnená obrazovka súhlasu OAuth a klient OAuth podľa návodu Home Assistanta.
- **Najmenšie oprávnenia:** integrácia žiada len čítanie údajov YouTube. Nahrávať, mazať ani komentovať nemôže. Viac nepovoľujte.
- **Kľúč zadávate sami:** tajomstvo klienta OAuth vložíte sami do formulára Home Assistanta. Keď si chcete nechať kópiu, tak len
  v trezore domácnosti: v konzole stroja `mozog` `domov-trezor vloz GOOGLE_OAUTH_KLIENT`.
- **Cena:** YouTube Data API je bez poplatku v rámci dennej kvóty, ktorú Google projektu pridelí.

## Postup pre človeka
1. V Google Cloud Console si založte projekt, zapnite YouTube Data API v3 a vytvorte klienta OAuth podľa oficiálnej dokumentácie
   Home Assistanta nižšie. Aplikáciu na obrazovke súhlasu zverejnite, inak Google prihlásenie po siedmich dňoch zruší.
2. V Home Assistante otvorte Nastavenia, Zariadenia a služby, Pridať integráciu, YouTube, prihláste sa a vyberte kanály.

## Postup pre agenta
- Nič nenastavuje. Integráciu nepridáva a prístup, klienta OAuth ani prihlásenie nepýta, nečíta ani nevypisuje.

## Nastavenie v Redimo Domov
V Redimo Domov sa nič nenastavuje.

## Ako overíte, že to funguje
V Home Assistante má senzor vybraného kanála názov posledného videa.

## Časté chyby
- **Senzory sa prestali obnovovať:** minula sa denná kvóta projektu, alebo aplikácia na obrazovke súhlasu ostala v testovacom
  režime.

## Ako to odpojiť a vymazať
V Home Assistante zmažte integráciu YouTube a v Prihlasovacích údajoch aplikácie aj klienta.
- **Odvolanie prístupu:** na stránke myaccount.google.com, Zabezpečenie, Aplikácie tretích strán s prístupom k účtu, odoberte
  prístup svojho projektu. V Google Cloud Console zmažte klienta OAuth alebo celý projekt. Kópiu v trezore odstráni
  `domov-trezor odober GOOGLE_OAUTH_KLIENT`.

## Súkromie a čo odchádza von
Google vidí, ktoré kanály Home Assistant sleduje, a internetovú adresu domácnosti. Čo pozeráte na televízore, integrácia
nehlási. Súhlas v Redimo Domov netreba, integráciu pripája len človek.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/youtube/
- https://developers.google.com/youtube/v3

## Overené
Integrácia YouTube so skutočným účtom: zatiaľ neoverené na zariadení.
