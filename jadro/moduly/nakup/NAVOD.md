# Nákupný zoznam

## Čo povedať
„Pridaj mlieko na nákup.“ „Treba kúpiť chlieb a vajcia.“ „Čo mám kúpiť?“ „Mlieko je kúpené.“ „Všetko je kúpené.“

## Čo to robí
- **Zapíše**, čo treba kúpiť, aj viac vecí naraz. Čo na zozname už je, druhýkrát nepridá.
- **Prečíta** zoznam, keď sa opýtate.
- **Odškrtne**, čo poviete, že je kúpené alebo netreba. Keď na zozname sedí viac vecí alebo sa len podobne volajú, vymenuje ich
  a počká na celý názov.
- Funguje bez internetu aj bez účtu AI. Sám od seba sa neozýva.

## Kde zoznam vidíte
- Na stránke **Domov** v časti Nákup. Dá sa tam pripísať, odškrtnúť aj vrátiť.
- V aplikácii Home Assistant v zoznamoch úloh ako **Nákup domácnosti**.
- V aplikácii Redimo Domov ho vidí a mení každý, kto smie ovládať celý dom, aj spoločný tablet.

Odškrtnuté veci zmiznú v noci. Dovtedy sa dajú na stránke Domov vrátiť.

## Dobré vedieť
- Medzi vecami hovorte „a“. Bežné veci rozozná aj bez toho („mlieko chlieb a vajcia“), dlhší názov nechá pokope („toaletný
  papier“).
- Zoznam je pre celú domácnosť, prečíta ho každému, kto sa opýta.
- Vlastné zoznamy úloh, ktoré ste si v Home Assistante založili sami, nemení.
- Keď máte zapnutý rozhovor s AI, zoznam pozná len vtedy, keď sa naň pýtate alebo doň niečo pridávate.

## Keď to nejde
**„Nákupný zoznam sa mi neozýva“:** povedzte to svojmu agentovi, zoznam založí príkazom `bin/domov sprav 09-moduly`.

## Ako to vypnúť
`bin/domov modul vypni nakup` a potom `bin/domov sprav 09-moduly`. Čo je na zozname, ostane v Home Assistante. Späť sa zapne
`bin/domov modul zapni nakup` a tým istým krokom.
