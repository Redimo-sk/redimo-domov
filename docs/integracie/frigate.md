# Kamery a záznam s Frigate

## Na čo to je
Frigate je domáci záznamník kamier. Nahráva obraz na váš disk a v obraze sám rozpozná osobu, auto alebo zviera. Home Assistant z
neho dostane kamery a snímače osôb. Dom snímač osoby použije len na upozornenie v aplikácii, a to až po súhlase. Čo s kamerami
robí dom, opisuje [kamery.md](kamery.md).

## Čo potrebujete
- Kamery s RTSP ([kamera_rtsp_onvif.md](kamera_rtsp_onvif.md)).
- Počítač alebo doplnok pre Frigate s dostatkom pamäte a výkonu, ideálne s urýchľovačom rozpoznávania, a disk na záznamy.
  Na stroji `ha` to môže byť priveľa ([POZIADAVKY.md](../POZIADAVKY.md)).
- Integráciu Frigate pre Home Assistant, ktorú vydávajú autori Frigate.
- Tabuľku pri vstupe, ktorá ľudí upozorní na kamery a záznam.

## Postup pre človeka
1. Nainštalujte Frigate podľa jeho návodu a nastavte v ňom kamery. Dĺžku uchovávania záznamov zvoľte čo najkratšiu.
2. Pridajte integráciu Frigate v Home Assistante podľa návodu Frigate.
3. Ďalej podľa [kamery.md](kamery.md): kamery do `kamery.zoznam`, `bin/domov modul zapni kamery` a `bin/domov sprav 09-moduly`.
4. Ak chcete upozornenie na osobu v aplikácii, dajte snímače osôb z Frigate do `kamery.osoby` a potvrďte
   `bin/domov suhlas obraz_kamery ano` a `bin/domov suhlas osoba_pri_dverach ano`.

## Postup pre agenta
- Smie: navrhnúť roly do profilu a na želanie človeka `bin/domov modul zapni kamery` a `bin/domov sprav 09-moduly`.
- Frigate neinštaluje ani nenastavuje, záznamy ani obraz nečíta. O súhlasy `obraz_kamery` a `osoba_pri_dverach` sa len opýta.
- Kamery ani záznam nikdy neovláda ([README.md](README.md), Bezpečnosť vo všetkých integráciách).

## Nastavenie v Redimo Domov
Kamery do `kamery.zoznam`, snímače osôb do `kamery.osoby` alebo `kamery.osoba_<miesto>`
([modul Kamery](../../jadro/moduly/kamery/NAVOD.md)). Snímače osôb z týchto rolí hlas ani AI nedostanú, ani keď ich ponúkne Home
Assistant. Bez súhlasu `osoba_pri_dverach` ich dom na nič nepoužije.

## Ako overíte, že to funguje
Kamery z Frigate ukazujú obraz v Home Assistante. `bin/domov over 09-moduly` nemá pri module kamery ✗. So súhlasom prejdite pred
kamerou pri dverách; aplikácia ukáže obraz.

## Časté chyby
- **Frigate spomaľuje celý počítač:** rozpoznávanie bez urýchľovača zaťaží procesor. Znížte počet kamier alebo rozlíšenie pre
  rozpoznávanie.
- **Disk sa zapĺňa:** skráťte uchovávanie záznamov vo Frigate.
- **Upozornenie na osobu neprišlo:** chýba súhlas `osoba_pri_dverach`, snímač nie je v `kamery.osoby`, alebo nedávno prišiel či
  odišiel člen domácnosti.

## Ako to odpojiť a vymazať
`bin/domov suhlas osoba_pri_dverach nie`, potom podľa [kamery.md](kamery.md). Integráciu Frigate v Home Assistante zmažte.
Záznamy a snímky vymažte vo Frigate alebo zmazaním jeho priečinka so záznamami; inak ostávajú na disku.

## Súkromie a čo odchádza von
Frigate nahráva a rozpoznáva doma, obraz ani záznamy nikam neposiela, kým mu nezapnete službu mimo domu. Záznamy sú citlivé
osobné údaje; kto má prístup k Frigate alebo Home Assistantu, vidí ich. Snímku v aplikácii ukáže dom len so súhlasom
`obraz_kamery`, obraz pri zistení osoby len so súhlasom `osoba_pri_dverach`. Dom nerozpoznáva tváre a obraz nedostane AI ani
Redimo.
Kamera nemá snímať ulicu ani cudzí pozemok. Kde sú záznamy, ukáže aj [UDAJE.md](../UDAJE.md).

## Oficiálna dokumentácia
- https://docs.frigate.video/
- https://docs.frigate.video/integrations/home-assistant/

## Overené
Modul Kamery so snímačom osoby z iného prístroja prešiel s vymyslenými zariadeniami (testy). Skutočný Frigate a jeho integrácia:
zatiaľ neoverené na zariadení.
