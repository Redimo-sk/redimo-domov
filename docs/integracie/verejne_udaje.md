# Verejné údaje z internetu (Frankfurter a Wikidáta)

## Na čo to je
Dom odpovie na niekoľko verejných otázok: kurz eura k inej mene (služba Frankfurter), počet obyvateľov vybranej krajiny a
výsledok posledných parlamentných volieb na Slovensku (Wikidáta). Bez súhlasu povie, že vyhľadávanie je vypnuté.

## Čo potrebujete
- Internet.
- Súhlas `hladanie_vo_svete`. Na začiatku je vypnutý.

## Postup pre človeka
1. Prečítajte si, čo súhlas znamená: `bin/domov suhlasy ucenie`.
2. Zapnite ho: `bin/domov suhlas hladanie_vo_svete ano`.

## Postup pre agenta
- Smie: ukázať človeku text súhlasu (`bin/domov suhlasy ucenie --json`) a po jeho odpovedi ju zapísať.
- Sám súhlas nezapína.

## Nastavenie v Redimo Domov
Nič ďalšie. Otázky rozpoznáva integrácia Redimo Domov v Home Assistante.

## Ako overíte, že to funguje
Povedzte „Aký je kurz dolára?“ alebo „Koľko obyvateľov má Slovensko?“. Odpoveď uvedie aj zdroj a dátum.

## Časté chyby
- **„Vyhľadávanie na internete je vypnuté“:** chýba súhlas.
- **„Teraz sa mi odpoveď nepodarilo overiť“:** služba neodpovedala alebo nejde internet. Skúste to neskôr.
- **Iné meny a krajiny:** dom pozná len krátky pevný zoznam.

## Ako to odpojiť a vymazať
`bin/domov suhlas hladanie_vo_svete nie`. O vymazanie záznamov žiadostí požiadajte danú službu.

## Súkromie a čo odchádza von
Do dopytu sa nikdy nekopíruje text rozhovoru ani jeho slová, služba dostane len pevný dopyt, napríklad menu. Vidí internetovú
adresu domácnosti.

## Oficiálna dokumentácia
- https://frankfurter.dev/
- https://www.wikidata.org/wiki/Wikidata:SPARQL_query_service

## Overené
Zatiaľ neoverené na zariadení.
