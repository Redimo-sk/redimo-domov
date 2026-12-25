# Vzduch a vlhkosť

## Čo povedať
„Aký je tu vzduch?“ „Aká je vlhkosť?“ „Treba vyvetrať?“ „Nepripomínaj mi vetranie.“

„Zapni odsávanie.“ „Vypni ventilátor v kúpeľni.“ „Nezapínaj ventilátor sama.“ Keď je v profile určený ventilátor.

„Zapni čističku.“ „Čistička naplno.“ „Stíš čističku.“ „Neriaď čističku.“ Keď je v profile určená čistička.

## Čo to robí
- **Na otázku povie, aký je vzduch**: vlhkosť, vydýchaný vzduch a jemný prach, len z toho, čo dom naozaj nameral.
- **Odsaje vlhkosť.** Ventilátor zapne od 65 percent a vypne pod 55, najneskôr po hodine. Keď dom spí, po dvadsiatich minútach.
- **Čistička je v noci tichá.** Cez deň jej dá automatický režim alebo výkon podľa prachu. Sám dom ju nezapne ani nevypne.
- **Raz za deň pripomenie vyvetranie**, keď je v miestnosti pol hodiny vlhko alebo vydýchané, nikto nespí, okno je zatvorené a
  vonku je sucho dosť na to, aby to pomohlo.
- **Človek má prednosť.** Čo na ventilátore alebo čističke prepnete, to dom dve hodiny nemení.

## Čo nastaviť
| Na stránke Domov | Čo |
|---|---|
| Vlhko je od | 65 percent, platí pre ventilátor aj pre vyvetranie |
| Pripomenúť vyvetranie | zapnuté; to isté urobí veta „nepripomínaj mi vetranie“ |
| Ventilátor podľa vlhkosti | zapnuté, keď je v profile ventilátor |
| Ventilátor vypnúť pod, beží najdlhšie | 55 percent a 60 minút |
| Čistička v noci potichu, cez deň podľa vzduchu | zapnuté, keď je v profile čistička |

Vlhkomery a snímače oxidu uhličitého a prachu netreba zapisovať, platia všetky v miestnosti. Do `roly.json` patrí:
- `vzduch.ventilator_<miestnosť>`: ventilátor, ktorý odsáva vlhkosť, aj vypínač, na ktorom je,
- `vzduch.vlhkost_<miestnosť>`: nepovinné, keď sa má rozhodovať len podľa jedného vlhkomera,
- `vzduch.cisticky`: čističky vzduchu.

## Dobré vedieť
- Zásuvku alebo vypínač, o ktorom dom nevie, že je na ňom ventilátor, sám nikdy nezapne.
- Keď ventilátoru hodina nestačí, znova sa zapne, až keď vlhkosť stúpne aspoň o osem percent, klesne pod hranicu, alebo po
  šiestich hodinách.
- Vlhkomer, ktorý sa tri hodiny neozval, neplatí. Keď stíchne počas odsávania, ventilátor po piatich minútach skončí.
- Vlhkomer v chladničke sa neráta. V záhrade, garáži a pivnici dom vyvetrať nenavrhuje.
- Hranice sú rozumný začiatok, nie lekárske hodnoty. Funguje bez internetu, len vlhkosť vonku vie z predpovede počasia.

## Ako to vypnúť
`bin/domov modul vypni vzduch` a potom `bin/domov sprav 09-moduly`.
