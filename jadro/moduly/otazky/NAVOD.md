# Otázky

## Čo povedať
„Čo vieš?“ „Koľko je hodín?“ „Aký je dnes deň?“ „Kto má dnes meniny?“ „Kedy zapadá slnko?“ „Aký je najbližší sviatok?“ „Ako sa voláš?“ „Ďakujem.“

„Aká je teplota v obývačke?“ „Je v detskej zima?“ „Koľko je vonku?“ „Aká je teplota v mrazničke?“ Keď je tam teplomer.

„Je zatvorené okno v spálni?“ „Čo je otvorené?“ „Je zamknuté?“ „Je zavretá garáž?“ Keď je tam snímač alebo zámok.

„Aké bude zajtra počasie?“ „Bude pršať?“ „Mám si vziať dáždnik?“ Keď je v profile predpoveď počasia.

„Čo máme zajtra v kalendári?“ „Aká je najbližšia udalosť?“ Keď je v profile spoločný kalendár.

„Kto je doma?“ „Je doma Peter?“ „Ktoré batérie sú slabé?“ „Uniká niekde voda?“

## Čo to robí
- **Odpovie na bežné otázky o dome a o dni** jednou alebo dvoma vetami, aj bez internetu a bez účtu AI.
- **Nič nemení.** Nič nezapne, nezatvorí ani neodomkne a ani sa na to neponúkne.
- **Nehádá.** Keď sa snímač neozýva, povie to aj s tým, odkedy. Čo nemá čím zistiť, to nevie.
- **Keď vete nerozumie**, povie to krátko a poradí, čo skúsiť.
- **Na otázky o kúrení, vzduchu, svetlách a dohľade odpovedajú ich moduly**, kým sú zapnuté.

## Čo nastaviť
Nič. Okná, dvere, zámky, teplomery, batérie a snímače vody a dymu si modul nájde sám podľa druhu a miestnosti. Do `roly.json`
patrí len to, čo sa z druhu nezistí, a iné moduly to používajú tiež:
- `pocasie.domov`: predpoveď počasia, `pocasie.teplota`: teplomer vonku, `pocasie.dazd`: dažďový snímač,
- `chladenie.mraznicka`, `chladenie.chladnicka`: teplomery, ktoré sa do teploty kuchyne nerátajú,
- `kalendar.rodina`: spoločný kalendár. Čo je v `kalendar.osobne`, to modul nečíta,
- `dvere.vchod`, `dvere.garaz`: vchod a garáž,
- `dom.nehlasit`: dvere, na ktoré sa človek nepýta, napríklad dvierka skrine.

## Dobré vedieť
- V izbe s viacerými teplomermi platí prostredná hodnota. Teplomer v bojleri, počítači, zásuvke alebo svetle sa neráta.
- Teplomer, ktorý sa tri hodiny neozval, neplatí. Dom povie, čo ukazoval naposledy.
- Kto je doma, vie dom z telefónov v profile. O kom to nič nehlási, o tom povie, že to nevie. Hosťa spomenie, len keď je doma.
- Kto je v dome a čo je v kalendári, povie každému, kto sa opýta. Udalosť, ktorá má ostať súkromná, do spoločného kalendára nepatrí.
- Predpoveď počasia je z internetu. Bez neho povie poslednú, ktorú má Home Assistant, alebo prizná, že ju nemá.
- Na „ahoj“ odpovie, len keď dom nemá účet AI. Inak patrí pozdrav rozhovoru.
- Rozhovoru sa tieto odpovede ako nástroj neponúkajú, preto touto cestou k poskytovateľovi AI nič nejde.

## Ako to vypnúť
`bin/domov modul vypni otazky` a potom `bin/domov sprav 09-moduly`.
