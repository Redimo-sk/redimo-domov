# Svetlá

## Čo to robí
- Rozumie vetám o všetkých svetlách naraz, o poschodí a o tom, čo ešte svieti.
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
Keď sa chystá zhasínať a vy ste ešte hore: „Nechaj svietiť.“ „Ešte som hore.“

„Zhasni všetko“ znamená len svetlá. Televízor ani iné zariadenia to nevypne.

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

- Poschodia sa nastavujú v Home Assistante: Nastavenia, Oblasti. Volajte ich Prízemie, Poschodie alebo Podkrovie.
- Prázdny dom sa pozná, len keď má každý člen domácnosti v profile svoju prítomnosť, napríklad telefón. Kým ju niekto
  nemá, nastavenie sa neukáže a dom nezhasína. Hosť ju mať nemusí.
- Pohyb v dome znamená, že doma niekto je, aj keď je to mačka. Vtedy sa v prázdnom dome nezhasína.
- S modulom Odchod a príchod zhasína prázdny dom on a nastavenie „Zhasnúť, keď nikto nie je doma“ sa neukáže.

## Ako to vypnúť
`bin/domov modul vypni svetla` a potom `bin/domov sprav 09-moduly`. Bežné povely ako „zapni svetlo v kuchyni“ fungujú ďalej.
