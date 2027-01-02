# Kamery cez go2rtc

## Na čo to je
go2rtc preberá obraz z kamier a posiela ho ďalej tak, aby ho Home Assistant ukázal rýchlo a bez oneskorenia. Home Assistant ho má
v sebe a používa ho sám. Tento návod je pre domácnosť, ktorá chce go2rtc ako samostatný program, napríklad pre kameru, ktorú
Home Assistant inak neukáže. Čo s kamerami robí dom, opisuje [kamery.md](kamery.md).

## Čo potrebujete
- Kameru s obrazom RTSP alebo inou podporovanou cestou ([kamera_rtsp_onvif.md](kamera_rtsp_onvif.md)).
- Pri samostatnom go2rtc počítač alebo doplnok, kde bude bežať, v domácej sieti.
- Na stroji `ha` pamäť navyše podľa počtu kamier ([POZIADAVKY.md](../POZIADAVKY.md)).

## Postup pre človeka
1. Skúste najprv kameru pridať priamo v Home Assistante. Ak obraz ide plynulo, samostatný go2rtc netreba.
2. Inak spustite go2rtc podľa jeho návodu a kameru v ňom pridajte. Prihlásenie do kamery zapíšte len do nastavenia go2rtc na tom
   počítači, nie do profilu domácnosti.
3. V Home Assistante pridajte kameru z go2rtc ako všeobecnú kameru s adresou, napríklad `rtsp://192.0.2.60:8554/vchod`.
4. Ďalej podľa [kamery.md](kamery.md): rola `kamery.zoznam`, `bin/domov modul zapni kamery` a `bin/domov sprav 09-moduly`.

## Postup pre agenta
- Smie: navrhnúť roly do profilu a na želanie človeka `bin/domov modul zapni kamery` a `bin/domov sprav 09-moduly`.
- go2rtc neinštaluje ani nenastavuje, prihlásenie ku kamere nepýta a obraz nečíta.
- Kamery nikdy neovláda ([README.md](README.md), Bezpečnosť vo všetkých integráciách).

## Nastavenie v Redimo Domov
Do profilu ide len kamera z Home Assistanta v roli `kamery.zoznam` a ďalšie roly podľa [modulu Kamery](../../jadro/moduly/kamery/NAVOD.md).
Dom go2rtc v tejto verzii sám nespúšťa ani nenastavuje.

## Ako overíte, že to funguje
Obraz kamery v Home Assistante naskočí do pár sekúnd. `bin/domov over 09-moduly` nemá pri module kamery ✗.

## Časté chyby
- **Obraz nejde:** nesedí adresa alebo prihlásenie v go2rtc. Otvorte jeho stránku na počítači, kde beží, a pozrite stav kamery.
- **Obraz ide, ale s oneskorením:** kamera posiela formát, ktorý treba prekódovať. Vyberte v kamere H.264, ak ho má.
- **Po reštarte počítača kamera chýba:** samostatný go2rtc sa nespustil sám. Nastavte mu spustenie pri štarte.

## Ako to odpojiť a vymazať
Postupujte podľa [kamery.md](kamery.md), potom kameru zmažte v Home Assistante aj v go2rtc. Samostatný go2rtc odinštalujte podľa
jeho návodu.

## Súkromie a čo odchádza von
go2rtc pracuje v domácej sieti a obraz ostáva doma. Jeho stránku ani porty nesprístupňujte z internetu: kto by sa k nim dostal,
videl by obraz kamier. Snímku v aplikácii ukáže dom len so súhlasom `obraz_kamery`, upozornenie na osobu len so súhlasom
`osoba_pri_dverach`. Obraz nedostane AI ani Redimo.

## Oficiálna dokumentácia
- https://github.com/AlexxIT/go2rtc
- https://www.home-assistant.io/integrations/go2rtc/

## Overené
Samostatný go2rtc aj go2rtc v Home Assistante so skutočnou kamerou: zatiaľ neoverené na zariadení.
