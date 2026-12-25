# Kamery

## Čo povedať
„Pošli mi snímku.“

Keď máte viac kamier, povedzte aj miesto: „Pošli mi snímku z dvora.“ „Ukáž mi fotku spred brány.“ „Pošli mi snímku
z kamery kuchyňa.“ „Ukáž kameru pri bráne.“ „Čo je pri bráne?“ „Kto je pri dverách?“ Obraz príde do telefónu.

So snímačom osôb sa môžete aj opýtať: „Je niekto vonku?“ „Vidíš niekoho na dvore?“ „Kedy bol niekto pri bráne?“ Odpoveď
platí za posledných 24 hodín, po reštarte Home Assistanta od neho.

## Čo to robí
- **Osoba vonku:** v noci, alebo keď nikto nie je doma, príde do telefónov správa s miestom a snímkou. Cez deň, keď je
  niekto doma, nepríde nič.
- **Domácich sa snaží nehlásiť:** osoba musí ostať vonku aspoň 10 sekúnd a vchodové dvere sa dve minúty pred jej
  príchodom ani potom nesmeli otvoriť. To isté miesto ohlási najviac raz za 10 minút.
- **Kamera bez obrazu:** keď je v Home Assistante nedostupná viac než hodinu, raz to napíše.

Osobu rozpoznáva kamera alebo program Frigate, nie tento modul. Bez takého snímača o osobách nič nehlási a na otázku
povie, že nevie. Snímač sa môže pomýliť, preto modul nenahrádza alarm.

## Čo nastaviť
| Kde | Čo | Na začiatku |
|---|---|---|
| Povedať o osobe vonku nahlas aj v noci | povie to, len keď je niekto doma a nie je zapnutý tichý režim | vypnuté |
| Noc od, Noc do | kedy je noc; patrí k modulu Hlásenia | 22:00 až 6:00 |

Tieto veci povedzte svojmu agentovi, zapíše ich do `roly.json` v profile domácnosti:

| Rola | Čo doň patrí |
|---|---|
| `kamery.zoznam` | kamery, ktoré má modul používať; bez nich sa nezapne |
| `kamery.osoba_dvor` | snímač osoby vonku na danom mieste; za podčiarkovníkom je id z `miestnosti.json` |
| `kamery.osoby` | ďalšie snímače osôb vonku; snímač vnútri domu sem nepatrí, v noci by hlásil domácich |
| `kamery.nehlasit` | kamery, ktorých výpadok nechcete hlásiť |
| `dvere.vchod` | snímače na vchodových dverách |
| `oznamenia.telefony` | telefóny na správy; bez nich sa správa ukáže v aplikácii Home Assistant, vždy bez obrazu |

- Kameru aj jej snímač osôb zaraďte v Home Assistante do rovnakej oblasti a pomenujte ich podľa miesta, napríklad Dvor.
- Telefón má patriť svojmu človeku: v aplikácii je prihlásený jeho účtom a ten je v časti Ľudia priradený jeho osobe.
- Prázdny dom sa pozná, len keď má každý člen domácnosti v profile svoju prítomnosť, alebo keď poviete „Odchádzame“.

## Súkromie
- Obraz príde len do telefónu správcu a dospelých členov. Dieťa a hosť dostanú iba text. Snímku na požiadanie dostane
  ten, kto o ňu požiadal v aplikácii pod svojím účtom. Kto hovorí na hlasovú jednotku, dom nevie, preto ide správcom.
- Hlasom sa kamera nedá vypnúť ani zapnúť a v izbe ju Kardea neukáže.
- Kamera nemá snímať ulicu ani cudzí pozemok a ľudí na ňu treba upozorniť, napríklad tabuľkou pri vstupe.
- Obraz nedostane AI ani Redimo. AI dostane len vetu, kedy bol niekto vonku.
- Snímky sú len u vás v `/media/redimo_domov/kamery`, najviac dve z každej kamery. Do 24 hodín ich prepíše prázdny
  obrázok, po dlhšom výpadku hneď po zapnutí. Kto má v Home Assistante účet, vidí v ňom kamery aj tieto snímky, preto ho
  nedávajte hosťom ani na spoločný tablet pri dverách.

## Keď to nejde
- **Osobu neohlásila:** pozrite v Home Assistante, či snímač osobu naozaj zistil a či práve nebol deň s niekým doma.
- **Hlási domácich:** doplňte vchodové dvere a skontrolujte, či medzi snímačmi nie je vnútorný.
- **Správa prišla bez obrázka:** telefón sa nevie spojiť s domom, alebo nepatrí osobe, ktorá smie obraz vidieť. Vtedy
  dom povie „Obraz nemám komu poslať“. Pozrite časť Čo nastaviť.
- **Na obrázku je len znak Home Assistanta:** kamera vtedy obraz nedala, hoci v Home Assistante vyzerá v poriadku.
- **Na obrázku je starý výjav:** niektoré kamery pri poruche pošlú poslednú snímku, ktorú mali. Dom to nespozná, preto si
  v kamere zapnite čas v obraze.
- **„Takú kameru nemám“:** kamera nemá miesto v názve ani správnu oblasť.
- **„Neodpovedá mi snímač“:** skontrolujte, či má kamera prúd a sieť a či beží Frigate.

## Ako to vypnúť
`bin/domov modul vypni kamery` a potom `bin/domov sprav 09-moduly`. Posledné snímky už potom nemá kto prepísať, preto
povedzte svojmu agentovi, nech zmaže obsah priečinka `/media/redimo_domov/kamery`.
