# Svetlá

## Čo to robí
- Jedným povelom zmeníte jas či farbu v izbe alebo ovládate celé poschodie či dom. Ak sa nedostupné svetlo do desiatich minút ozve rozsvietené, dostane rovnaký povel.
- „Vypni všetko“ vypne svetlá, televízor a hudbu. Kúrenie, zásuvky, spotrebiče, sieť aj alarm nechá tak.
- Desať minút po odchode všetkých zhasne, čo ostalo svietiť. Nové svetlá nechá svietiť. Pri neistej prítomnosti nezhasína.
- V noci počká na nastavený čas aj na to, kým všetci spia. Pri filme či pohybe po dome nezhasína.
  V izbe bez snímača pohybu sa raz za noc spýta cez telefón. Zhasne až po štvrťhodine bez odpovede. Odpovedzte tlačidlom pod správou, hlasom alebo vypínačom. Čo znova zažnete, tú noc nechá svietiť.
- Pri pohybe potme rozsvieti. Bez pohybu po chvíli zhasne. Ručne zapnuté svetlo svieti aspoň dvakrát dlhšie. Pri zapnutom televízore alebo výpadku snímača nezhasne.
  Ak sami zhasnete, svetlo sa automaticky rozsvieti až po tom, čo bude izba chvíľu prázdna.
- **Film** stlmí svetlá pri televízore na 10 %, nestmievateľné zhasne, nočné a ozdobné nechá. Bežné správy dom len napíše.
  Svetlá vráti po „Koniec filmu“, minúte s vypnutým televízorom alebo polhodine bez prehrávania. Výpadok spojenia neznamená vypnutie. Ručné zmeny vrátane farby aj tichý režim prevzatý nocou ponechá.
- **Scény** uložia jas a farbu svetiel jednej izby aj po reštarte či aktualizácii. Dospelý môže uložiť najviac dvadsať scén a mazať ich. Názov nesmie byť menom izby, zariadenia ani povelu.
  Dom oznámi, keď svetlo nepotvrdí jas či farbu. Zásuvku, zámok, bránu, ventil ani kúrenie do scény nedá.
- **Ozdobné svetlá** z roly `svetla.ozdobne` svietia v sezóne od súmraku a ráno od zvoleného času do svitania. Večer zhasnú až po nastavenom čase, keď všetci spia.
  Ručnú voľbu ponechá do konca večera či rána. Nedostupné svetlo zapne po pripojení. V prázdnom dome ozdoby vypne, ak to v nastaveniach nezmeníte. Inú zásuvku nezapne.

## Čo povedať
„Zhasni všetky svetlá.“ „Zhasni všetko.“ „Zapni svetlá na prízemí.“ „Je zapnuté svetlo v spálni?“ „Ktoré svetlá svietia?“
„Rozsvieť v spálni na päťdesiat percent.“ „Stlm svetlo v obývačke.“ „Viac svetla v kuchyni.“ „Rozsvieť v kuchyni naplno.“
„Zmeň farbu svetla v obývačke na modrú.“ „Daj teplé svetlo v kuchyni.“ „Vypni všetko.“

Bez názvu izby platí tá, kde hovoríte. „Rozsvieť“ zapne celú izbu. Inak dom upraví len svietiace svetlá a povie, ktoré nevedia meniť jas či farbu.
„Nechaj svietiť.“ „Ešte som hore.“ „Zhasni všetko“ platí len pre svetlá. „Vypni všetko“ vypne aj televízor a hudbu.

„Ideme pozerať film.“ „Koniec filmu.“ „Ulož svetlá ako večera.“ „Zapni scénu večera.“ „Vymaž scénu večera.“ „Aké mám scény?“
„Zapni vianočné svetlá.“ „Vypni ich na dnes.“ Pri scéne povedzte slovo svetlá alebo scéna, samotné „zapni…“ je iný povel.

## Čo nastaviť
| Kde | Čo | Na začiatku |
|---|---|---|
| Rozsvecovať pri pohybe | zapne alebo vypne svetlá na pohyb | zapnuté |
| Zhasnúť po minútach bez pohybu | ako dlho svieti bez pohybu | 3 minúty |
| Rozsvecovať, keď je jas pod | len pri snímači jasu; bez neho rozhoduje západ slnka | 50 lx |
| Zhasnúť, keď nikto nie je doma | prázdny dom | zapnuté |
| Zhasnúť zabudnuté svetlá v noci | keď už všetci spia | zapnuté |
| Zabudnuté svetlá zhasnúť najskôr o | po tomto čase dom počká, kým všetci spia | jedna v noci |
| Ozdobné svetlá od dňa, do dňa | obdobie, deň a mesiac, napríklad 1. 12 | 1. 12 až 6. 1 |
| Ozdobné svetlá večer zhasnúť najskôr o | potom až keď všetci spia | 22:30 |
| Ozdobné svetlá ráno rozsvietiť o | ak je ešte tma; zhasnú so svitaním | 6:00 |
| Ozdobné svetlá vypnúť, keď nikto nie je doma | len keď dom vie, kto je doma | zapnuté |

Tieto veci povedzte svojmu agentovi, zapíše ich do `roly.json` v profile domácnosti:

| Rola | Čo doň patrí |
|---|---|
| `svetla.kuchyna` | svetlá izby, aj také, ktoré zapína obyčajný vypínač; za bodkou je id izby |
| `svetla.pohyb_kuchyna` | snímač pohybu, ktorý má v izbe rozsvecovať |
| `svetla.jas_kuchyna` | snímač jasu v izbe |
| `svetla.nezhasinat` | čo má svietiť, aj keď sa zhasína celý dom, napríklad akvárium |
| `svetla.nocne` | nočné svetielko, ktoré má svietiť do rána |
| `svetla.ozdobne` | ozdobné svetlá a zásuvky, napríklad stromček; dom ich sám nepridá |
| `tv.televizory` | televízory pre film; televízor druhu tv v oblasti izby nájde aj sám |

Jedno svetlo menom: „Nastav nočnú lampu na dvadsať percent.“ Dom mená neskloňuje. Tvar, ktorý hovoríte, pridajte svetlu
v Home Assistante ako alias, alebo ho agent zapíše do `moduly/svetla.json`, potom platí vo všetkých vetách vyššie:
`{"svetla": [{"entita": "light.nocna_lampa", "tvary": ["nočnú lampu"]}]}`

- Poschodia sa nastavujú v Home Assistante: Nastavenia, Oblasti. Volajte ich Prízemie, Poschodie alebo Podkrovie.
- Prázdny dom musí poznať prítomnosť každého člena okrem hostí, napríklad podľa telefónu. Inak nastavenie skryje a nezhasína. Aj pohyb mačky znamená, že je niekto doma.
- S modulom Odchod a príchod zhasína prázdny dom on a nastavenie „Zhasnúť, keď nikto nie je doma“ sa neukáže.

## Ako to vypnúť
`bin/domov modul vypni svetla` a potom `bin/domov sprav 09-moduly`. Bežné povely ako „zapni svetlo v kuchyni“ fungujú ďalej.

## Farba a pomalé zhasínanie

„Daj svetlo v spálni na modro a na polovicu.“ Dom skontroluje jas aj farbu. Ak jas nepoviete a svetlo hlási menej ako
10 %, pri farebnom odtieni pridá na 40 %. Pri bielej jas ponechá. „Daj teplejšie svetlo v spálni“ posunie bielu o 900 K
v medziach žiarovky a rozsahu 2 700 až 6 500 K. Do 90 sekúnd z rovnakého miesta stačí „teplejšie“, inak ide o kúrenie.
„Vráť to, ako to bolo“ platí 15 minút. Predtým zhasnuté svetlo zhasne. Ak pri rozsvietenom nepoznal jas aj odtieň,
nechá ho tak. Nový povel, vypnutie vypínača v izbe alebo poplach zrušia čakanie na oneskorené žiarovky.

„Pomaly zhasni svetlo v spálni za dvadsať minút.“ Trvanie je 1 až 120 minút, bez času 20 minút.
„Zruš to“ ponechá aktuálny jas. Zhasínanie sa zastaví aj pri zmene svetla alebo poplachu.

## Biela podľa slnka
Vyberte svetlá v role `svetla.podla_dna` a zapnite „Biela podľa slnka“. Na začiatku je vypnutá.
Cez deň má biela 4 000 K, po západe slnka 2 700 K. Obe hodnoty môžete zmeniť. Dom odtieň kontroluje každých päť minút. Ručnú farbu alebo scénu ponechá do zhasnutia.
