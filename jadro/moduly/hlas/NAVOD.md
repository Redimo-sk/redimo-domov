# Hlásenia

## Čo to robí
Dom vám povie, čo treba vedieť: v jednej izbe alebo všade. Keď má byť ticho, správu len napíše. Hlásenia používajú aj
ostatné moduly, preto tento modul nechajte zapnutý.

- Po prvom rozhovore v izbe začujete: „Ešte sa predstavím. Som Kardea, hlasová asistentka s umelou inteligenciou. Môžem
  sa mýliť, dôležité veci si preto overte.“
- V izbe sa ozve hlasová jednotka, a keď ju izba nemá alebo nefunguje, jej reproduktor.
- Keď hlasová jednotka ostane visieť v počúvaní alebo odpovedi dlhšie než dve minúty, dom ju znovu načíta, najviac
  dvakrát za hodinu. Keď to nepomôže, napíše vám to.
- Keď nejde internet, hovorí miestny hlas. Znie trochu inak.
- Dve správy naraz sa neprekrikujú, druhá počká. Keby čakala viac než minútu, len sa napíše.
- Pri nebezpečenstve, napríklad pri úniku vody, sa dom ozve aj v noci.
- Keď sa správa nikde neozve, dom ju napíše. Či ju niekto naozaj počul, vedieť nemôže.

## Čo povedať
„Zapni tichý režim.“ „Už hovor zase nahlas.“ „Ideme na dovolenku.“ „Vrátili sme sa z dovolenky.“

„Odomkni predné dvere.“ „Otvor garáž.“ „Vypni alarm.“ „Zapni bojler.“ Toto dom nikdy neurobí sám. Pošle žiadosť do
telefónu, a až keď ju do minúty potvrdíte, vykoná ju. Hlasom sa potvrdiť nedá.

„Zamkni.“ „Zapni alarm.“ „Zatvor vodu.“ „Vypni bojler.“ Na toto potvrdenie netreba.

Oboje funguje, len keď to vlastník povolil v profile domácnosti (`citlive` v `domacnost.json`).

## Čo nastaviť
| Kde | Čo |
|---|---|
| Tichý režim | nič sa nepovie nahlas, len napíše |
| Noc od, Noc do | v noci platí to isté; na začiatku je to od desiatej večer do šiestej ráno |
| Dovolenka | dom vie, že ste dlhšie preč; využívajú to ďalšie moduly |

Tieto veci povedzte svojmu agentovi, zapíše ich do profilu domácnosti:
- do ktorých telefónov má dom písať (`oznamenia.telefony` v `roly.json`); bez toho sa správa ukáže v aplikácii Home Assistant,
- v ktorých izbách má znieť správa pre celý dom (`hlasenia` v `miestnosti.json`); poplach pri vode, dyme a plyne zaznie všade,
- ktorým tlačidlom vnútri sa dá žiadosť potvrdiť bez telefónu (`potvrdenie.tlacidlo` v `roly.json`). Tlačidlo musí byť
  skutočné, také, čo sa stláča prstom, a v izbe s hlasovou jednotkou alebo reproduktorom: dom pri ňom najprv povie, čo sa otvorí a odkiaľ žiadosť prišla.

## Ako to vypnúť
`bin/domov modul vypni hlas` a potom `bin/domov sprav 09-moduly`. Moduly, ktoré hlásenia potrebujú, sa vypnú tiež.
