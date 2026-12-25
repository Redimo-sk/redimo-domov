# Svetlá

## Čo to robí
- Rozumie vetám o všetkých svetlách naraz, o poschodí a o tom, čo ešte svieti. Nastaví jas aj farbu izby.
- Na „Vypni všetko“ vypne svetlá, televízor a hudbu. Kúrenia, zásuviek, spotrebičov, siete ani alarmu sa nedotkne.
- Keď všetci odídu, po desiatich minútach zhasne, čo ostalo svietiť. Čo sa zapne až po odchode, nechá svietiť.
- V noci zhasne zabudnuté svetlá, najskôr v čase, ktorý nastavíte, a až keď už nikto nie je hore. Kým pozeráte film alebo
  chodíte po dome, počká. V izbe bez snímača pohybu sa raz za noc spýta správou do telefónu, počká štvrť hodiny a zhasne, len
  keď sa nikto neozve. Odpovedať môžete tlačidlom pod správou, hlasom alebo hociktorým vypínačom. Čo si potom zažnete znova,
  to tú noc nechá svietiť.
- V izbe so snímačom pohybu rozsvieti, keď je tma, a po chvíli bez pohybu zhasne. Čo zapnete sami, svieti aspoň dvakrát
  tak dlho a kým v izbe ide televízor, nezhasne. Čo sami zhasnete, samo znova nerozsvieti, kým izba nebude chvíľu prázdna.

Prázdny dom sa nezhasína, keď dom nevie, či ste doma, a izba s pohybom, keď jej snímač neodpovedá.

## Čo povedať
„Zhasni všetky svetlá.“ „Zhasni všetko.“ „Zapni svetlá na prízemí.“ „Je zapnuté svetlo v spálni?“ „Ktoré svetlá svietia?“
„Rozsvieť v spálni na päťdesiat percent.“ „Stlm svetlo v obývačke.“ „Viac svetla v kuchyni.“ „Rozsvieť v kuchyni naplno.“
„Zmeň farbu svetla v obývačke na modrú.“ „Daj teplé svetlo v kuchyni.“ „Vypni všetko.“

Bez miestnosti platí tá, v ktorej to poviete. Keď v izbe niečo svieti, mení sa len to; „rozsvieť“ platí pre celú izbu. Svetlo,
ktoré jas alebo farbu nevie, to povie a zapne sa len na „rozsvieť“.

Keď sa chystá zhasínať a vy ste ešte hore: „Nechaj svietiť.“ „Ešte som hore.“

„Zhasni všetko“ znamená len svetlá. Televízor a hudbu vypne až „Vypni všetko“.

## Čo nastaviť
| Kde | Čo | Na začiatku |
|---|---|---|
| Rozsvecovať pri pohybe | zapne alebo vypne svetlá na pohyb | zapnuté |
| Zhasnúť po minútach bez pohybu | ako dlho svieti bez pohybu | 3 minúty |
| Rozsvecovať, keď je jas pod | len pri snímači jasu; bez neho rozhoduje západ slnka | 50 lx |
| Zhasnúť, keď nikto nie je doma | prázdny dom | zapnuté |
| Zhasnúť zabudnuté svetlá v noci | keď už všetci spia | zapnuté |
| Zabudnuté svetlá zhasnúť najskôr o | skôr nezhasne nič, neskôr áno, kým je niekto hore | jedna v noci |

Tieto veci povedzte svojmu agentovi, zapíše ich do `roly.json` v profile domácnosti:

| Rola | Čo doň patrí |
|---|---|
| `svetla.kuchyna` | svetlá izby, aj také, ktoré zapína obyčajný vypínač; za bodkou je id izby |
| `svetla.pohyb_kuchyna` | snímač pohybu, ktorý má v izbe rozsvecovať |
| `svetla.jas_kuchyna` | snímač jasu v izbe |
| `svetla.nezhasinat` | čo má svietiť, aj keď sa zhasína celý dom, napríklad akvárium |
| `svetla.nocne` | nočné svetielko, ktoré má svietiť do rána |

Jedno svetlo menom: „Nastav nočnú lampu na dvadsať percent.“ Dom mená neskloňuje. Tvar, ktorý hovoríte, pridajte svetlu
v Home Assistante ako alias, alebo ho agent zapíše do `moduly/svetla.json`, potom platí vo všetkých vetách vyššie:
`{"svetla": [{"entita": "light.nocna_lampa", "tvary": ["nočnú lampu"]}]}`

- Poschodia sa nastavujú v Home Assistante: Nastavenia, Oblasti. Volajte ich Prízemie, Poschodie alebo Podkrovie.
- Prázdny dom sa pozná, len keď má každý člen domácnosti v profile svoju prítomnosť, napríklad telefón. Kým ju niekto
  nemá, nastavenie sa neukáže a dom nezhasína. Hosť ju mať nemusí.
- Pohyb v dome znamená, že doma niekto je, aj keď je to mačka. Vtedy sa v prázdnom dome nezhasína.
- S modulom Odchod a príchod zhasína prázdny dom on a nastavenie „Zhasnúť, keď nikto nie je doma“ sa neukáže.

## Ako to vypnúť
`bin/domov modul vypni svetla` a potom `bin/domov sprav 09-moduly`. Bežné povely ako „zapni svetlo v kuchyni“ fungujú ďalej.
