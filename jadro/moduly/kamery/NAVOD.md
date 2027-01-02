# Kamery

## Čo si môžete zapnúť v aplikácii
Obraz aj upozornenie na osobu sú na začiatku vypnuté. Súhlas `obraz_kamery` dovolí aplikácii ukázať snímku tomu,
kto má právo na danú kameru. Batériovú kameru označte v profile, aby si aplikácia snímku vypýtala až po ťuknutí.

Ak dovolíte aj `osoba_pri_dverach`, pri zistení osoby môže aplikácia ukázať obraz najviac na 90 sekúnd.
Použije kameru toho istého zariadenia alebo jedinú zodpovedajúcu kameru v mieste snímača. Pri nejasnom priradení
ani pri batériovej kamere obraz sama neotvorí. Nedávny príchod alebo odchod člena podľa údajov domu upozornenie potlačí.
Dom nerozpoznáva tváre. Ak sa telefón ozve neskoro, môže sa ukázať aj vlastný príchod.

Obraz z kamier sa dá ďalej pozerať priamo v Home Assistante. Kto tam má účet, vidí ho, preto účet nedávajte hosťom ani na
spoločný tablet pri dverách.

## Čo to robí
- Hlasové odpovede o ľuďoch a posielanie snímok správou zostávajú vypnuté.
- **Kamera bez obrazu:** keď je kamera v Home Assistante nedostupná viac než hodinu, raz to napíše do všetkých telefónov,
  pri kamere, ktorá vypadáva stále dokola, najviac raz denne. Ktorá kamera to je, správa nepovie, lebo ju môže dostať aj hosť.
  Uvidí to správca v Home Assistante.
- **Staré snímky:** snímky, ktoré na disku ostali z verzie 2026.12.1, hneď po aktualizácii prepíše prázdnym obrázkom. Ak sa to
  nepodarí, skúša to každú polhodinu. Nové snímky nerobí.

## Čo povedať
Na „Je niekto vonku?“, „Kedy bol niekto pri bráne?“, „Pošli mi snímku“ a podobné vety dom každému odpovie rovnako:
„Upozornenia a snímky z kamier sú v tejto verzii vypnuté.“ Tieto otázky nedostane ani AI.

## Čo nastaviť
Tieto veci povedzte svojmu agentovi, zapíše ich do `roly.json` v profile domácnosti:

| Rola | Čo doň patrí |
|---|---|
| `kamery.zoznam` | kamery, ktoré má modul sledovať; bez nich sa nezapne |
| `kamery.bateriove` | kamery, ktoré aplikácia smie prebudiť iba po ťuknutí |
| `kamery.nehlasit` | kamery, ktorých výpadok nechcete hlásiť |
| `kamery.osoba_dvor`, `kamery.osoby` | snímače osôb chránené pred hlasom a AI. Pre upozornenie v aplikácii použite `kamery.osoby` |

Ostatné roly a voľby z predošlej verzie môžu v profile ostať, nič nepokazia. Výpadok kamery bez telefónov ukáže aplikácia Home
Assistant.

## Súkromie
- Hlasom sa kamera nedá vypnúť ani zapnúť a v izbe ju asistentka neukáže.
- Snímače kamier a snímače osôb z rolí hlas ani AI nedostanú, ani keď ich ponúkne Home Assistant.
- Obraz ani nič iné z kamier nedostane AI ani Redimo.
- Kamera nemá snímať ulicu ani cudzí pozemok a ľudí na ňu treba upozorniť, napríklad tabuľkou pri vstupe.

## Keď to nejde
- **Správa o výpadku neprišla:** kamera musí byť v Home Assistante nedostupná celú hodinu. Kamery v `kamery.nehlasit` sa
  nehlásia.
- **V priečinku `/media/redimo_domov/kamery` je stále obrázok s výjavom:** dom sa nevie spojiť sám so sebou. Pozrite, či Home
  Assistant beží na adrese z profilu.

## Ako to vypnúť
`bin/domov modul vypni kamery` a potom `bin/domov sprav 09-moduly`. Staré snímky už potom nemá kto prepísať, preto
povedzte svojmu agentovi, nech zmaže obsah priečinka `/media/redimo_domov/kamery`.
