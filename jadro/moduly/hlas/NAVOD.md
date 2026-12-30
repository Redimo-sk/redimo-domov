# Hlásenia

## Čo to robí
Dom vám povie, čo treba vedieť: v jednej izbe alebo všade. Keď má byť ticho, správu len napíše. Hlásenia používajú aj
ostatné moduly, preto tento modul nechajte zapnutý.

- Po prvom rozhovore sa asistentka raz predstaví: je umelá inteligencia, môže sa mýliť, čo si pamätá a kto to vypne. V ďalšej izbe
  povie raz len to prvé. Novému členovi domácnosti to raz napíše do telefónu.
- V izbe sa ozve hlasová jednotka, a keď ju izba nemá alebo nefunguje, jej reproduktor.
- Keď hlasová jednotka ostane visieť v počúvaní alebo odpovedi dlhšie než dve minúty, dom ju znovu načíta, najviac
  dvakrát za hodinu. Keď to nepomôže, napíše vám to.
- Keď nejde internet, hovorí miestny hlas. Znie trochu inak.
- Dve správy naraz sa neprekrikujú, druhá počká. Keby čakala viac než minútu, len sa napíše.
- Pri nebezpečenstve, napríklad pri úniku vody, sa dom ozve hneď a aj v noci. Správu, ktorú práve hovorí, preruší a napíše
  vám ju.
- Keď sa správa nikde neozve, dom ju napíše. Či ju niekto naozaj počul, vedieť nemôže.
- Sleduje, či je ešte niekto hore: podľa pohybu, vypínačov, televízora, hudby, hlasu a dverí. Kým je, dom nič nezhasne,
  nestíši ani neuberie z tepla len preto, že je veľa hodín. Tento údaj z domu neodchádza a nikde sa nezbiera.

- Meno asistentky si zvolíte vy alebo si ho vyberie sama. Hlasová jednotka počúva na budiace slovo, pre ktoré má model.
  Zmena mena toto slovo nezmení. Na otázku „Ako sa voláš?“ vám asistentka povie aj to, ako ju osloviť.

**Pred každou odpoveďou ju oslovte.** Hlasová jednotka po každej vete domu prestane počúvať, aj keď sa vás asistentka niečo opýta.
Veta z televízora alebo hudby sa tak nestane povelom. Keď asistentka nerozumie, raz to povie a pripomenie nové oslovenie.
- Počúvanie bez oslovenia je v tejto verzii úplne vypnuté. Vráti sa v niektorej z ďalších verzií, keď bude bezpečne fungovať
  iba v tichej izbe.
- Rozhovor skončíte slovom „ticho“, „nič“ alebo „to je všetko“. Kým zvoní budík, vypnete ním budík.

**Prirodzený hlas.** Keď máte účet Google alebo Mistral a dovolíte to, asistentka môže hovoriť prirodzenejšie. Povedzte „predstav
hlasy“ a z troch si jeden vyberte. Kým nevyberiete, hovorí miestny. Google má prednosť, hlasy Mistralu majú po slovensky prízvuk.
- Dovolíte to príkazom `bin/domov suhlas prirodzeny_hlas ano`, slovom `nie` to odvoláte. K účtu potom ide text každej odpovede
  a každého hlásenia. Tisíc viet stojí dolár až dva. Ráta sa to do mesačnej sumy na AI, a keď sa minie, hovorí miestny. Za
  deň odíde najviac 30 000 znakov.
- Keď sa hlas do dvoch sekúnd neozve alebo nejde internet, tú istú vetu povie miestny.
- Nebezpečenstvo hlási miestny hlas. Prirodzený sa skúsi, len keby sa miestny neozval na žiadnom zariadení v izbe.

**Rozhovor, ktorý vie o dnešku.** Keď máte účet AI a dovolíte to, na „mám si vziať dáždnik?“ alebo „čo ma dnes čaká?“ dostanete
odpoveď hneď. Dom k otázke pridá krátky súhrn: deň a sviatok, počasie, spoločný kalendár na dnes a zajtra a čo je otvorené. Čo dom
nevie, to asistentka prizná.
- Bez vášho súhlasu nič z toho k AI nejde. Dáte ho príkazom `bin/domov suhlas rozhovor_dnes ano`, slovom `nie` ho odvoláte.
- Kto je doma a najviac päť zapamätaných viet k otázke pridá, len keď sa pýtate zo svojho telefónu. Hlasová jednotka nevie, kto
  hovorí, preto ich nepridá, a hosťovi nikdy. Osobné kalendáre ani opis a miesto udalosti k AI nejdú nikdy.

## Čo povedať
„Ešte som hore.“ „Nechaj svietiť.“ Dom tri hodiny nič sám nezhasne ani nestíši. „Dobrú noc.“ Dom odvtedy vie, že sa spí.

„Nové svetlo je v kuchyni.“ „Zaraď novú zásuvku do spálne.“ „Nové zariadenie nepoužívaj.“

„Zapni tichý režim.“ „Už hovor zase nahlas.“ „Ideme na dovolenku.“ „Vrátili sme sa z dovolenky.“
„Kto si?“ „Si človek?“ „Nahrávaš ma?“ „Kde sú moje slová?“ Odpovie aj bez internetu a podľa toho, čo dom naozaj používa.
„Ako sa voláš?“ „Odteraz sa voláš Iris.“ „Vyber si meno sama.“ Nové meno potvrdí správca v telefóne.
„Zopakuj to.“ „Čo si povedala?“ Povie znova, čo v tej izbe naposledy zaznelo, najviac desať minút staré.
„Počúvaj aj po odpovedi.“ povie, že je to v tejto verzii vypnuté. „Nepočúvaj bez oslovenia.“ potvrdí súčasný stav.
„Ticho.“ „To je všetko.“
„Predstav hlasy.“ „Druhý hlas.“ „Hovor miestnym hlasom.“
„Vypni súhrn dňa.“ „Zapni súhrn dňa.“ Platí to pre rozhovor s AI, keď ste ho povolili.

„Odomkni predné dvere.“ „Otvor garáž.“ „Vypni alarm.“ „Zapni bojler.“ Toto dom nikdy neurobí sám. Pošle žiadosť do
telefónu, a až keď ju do minúty potvrdíte, vykoná ju. Hlasom sa potvrdiť nedá.
„Zamkni.“ „Zapni alarm.“ „Zatvor vodu.“ „Vypni bojler.“ Na toto potvrdenie netreba.

Oboje funguje, len keď to správca povolil v profile domácnosti (`citlive` v `domacnost.json`).

## Čo nastaviť
| Kde | Čo |
|---|---|
| Tichý režim | nič sa nepovie nahlas, len napíše |
| Noc od, Noc do | v noci platí to isté; na začiatku je to od desiatej večer do šiestej ráno |
| Dovolenka | dom vie, že ste dlhšie preč; využívajú to ďalšie moduly |
| Hlas asistentky | miestny alebo jeden z troch prirodzených; vidíte to, až keď ste ich povolili |
| Rozhovor vie o dnešku | súhrn dňa pre AI; vidíte ho, až keď ste ho povolili |

Tieto veci povedzte svojmu agentovi, zapíše ich do profilu domácnosti:
- do ktorých telefónov má dom písať (`oznamenia.telefony` v `roly.json`); bez toho, alebo keď sa nedá poslať ani do jedného, sa
  správa ukáže v aplikácii Home Assistant,
- v ktorých izbách má znieť správa pre celý dom (`hlasenia` v `miestnosti.json`); poplach pri vode, dyme a plyne zaznie všade,
- ktorým tlačidlom vnútri sa dá žiadosť potvrdiť bez telefónu (`potvrdenie.tlacidlo` v `roly.json`). Tlačidlo musí byť
  skutočné, také, čo sa stláča prstom, a v izbe s hlasovou jednotkou alebo reproduktorom: dom pri ňom najprv povie, čo sa otvorí a odkiaľ žiadosť prišla.

## Ako to vypnúť
`bin/domov modul vypni hlas` a potom `bin/domov sprav 09-moduly`. Moduly, ktoré hlásenia potrebujú, sa vypnú tiež.
