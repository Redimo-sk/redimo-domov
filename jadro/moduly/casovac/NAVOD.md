# Minútky

## Čo povedať
„Nastav minútku na cestoviny na osem minút.“ „Koľko ostáva?“ „Pridaj dve minúty.“ „Zruš minútku.“

## Čo to robí
- **Ozve sa tam, kde ste ju spustili.** V kuchyni povie „Minútka na cestoviny skončila“ v kuchyni. Minútku, ktorú ste zadali v
  telefóne, napíše do toho istého telefónu a nikomu inému. Jej názov sa nedozvie nikto iný, ani na stránke Domov.
- **Keď váš telefón práve nevidno,** správa naň počká, najviac deň. Dom zatiaľ povie len „Minútka skončila“, v noci a v tichom
  režime nič.
- **Zaznie aj v noci a v tichom režime,** lebo ste si ju vypýtali. Len v jednej miestnosti a raz.
- **Prežije reštart domu.** Čo medzitým uplynulo, povie hneď po štarte aj s časom, kedy to malo byť. Staršie než pol hodiny už
  len napíše.
- Naraz ich môže bežať dvanásť, každá s vlastným názvom, najdlhšia na jeden deň.
- Funguje bez internetu aj bez účtu AI.

## Dobré vedieť
- „Zruš minútku“ zruší tú z miestnosti, v ktorej hovoríte. Keď nie je jasné, ktorú myslíte, vymenuje ich. „Zruš všetky
  minútky“ platí pre celý dom.
- Bežiace minútky vidno na stránke **Domov**, dajú sa tam aj zrušiť.
- Keď miestnosť nemá čím hovoriť alebo hlasová jednotka práve nejde, správa príde do telefónov domácnosti.
- Aby dom spoznal váš telefón, musí byť v profile medzi telefónmi, kam smie písať (`oznamenia.telefony`), a prihlásený vaším
  účtom. Telefón, ktorý dlho leží, môže správu ukázať o chvíľu neskôr. Kde ide o sekundy, povedzte minútku hlasovej jednotke.
- Na určitú hodinu alebo deň je pripomienka: „Pripomeň mi o šiestej zavolať mame.“ „O hodinu vypni rúru“ je tiež pripomienka.
- **Povel na neskôr** vie dom s účtom AI: „O dvadsať minút zhasni v kuchyni.“ Najviac o 24 hodín a desať naraz. Keď sa v tom čase nepodarí,
  alebo chýba potvrdenie, povie to pri pôvodnej hlasovej jednotke. Z telefónu odpovedá súkromne na ten istý telefón.
  V tichu nehovorí. Hosť dostane odpoveď len v pôvodnej izbe po skončení ticha. Ak súkromnú správu nemožno doručiť,
  zostane uložená a dom skúsi doručiť iba správu. Aj nedoručené správy zaberajú miesto v desiatich záznamoch.
  Zámky, brány, alarm, vodu ani ohrev neodloží. „Čo máš naplánované?“ a „Zruš, čo si mala spraviť neskôr“ fungujú
  aj bez účtu AI. Po reštarte sa povel nikdy nespustí dodatočne. Pri prerušení výkonu treba skontrolovať stav zariadenia.
- Pozastaviť minútku sa nedá, len predĺžiť, skrátiť alebo zrušiť.

## Ako to vypnúť
`bin/domov modul vypni casovac` a potom `bin/domov sprav 09-moduly`. Vety o časovači potom obslúži sám Home Assistant: zazvoní na
hlasovej jednotke, po reštarte však jeho časovače zmiznú. Späť sa zapne `bin/domov modul zapni casovac` a tým istým krokom.
