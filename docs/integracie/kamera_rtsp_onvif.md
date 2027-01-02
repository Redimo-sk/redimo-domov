# Všeobecná kamera RTSP alebo ONVIF

## Na čo to je
Väčšina sieťových kamier posiela obraz cez RTSP a mnohé sa dajú nastaviť cez ONVIF. Home Assistant ich pripojí bez účtu výrobcu a
bez internetu. Čo s kamerami robí dom, opisuje [kamery.md](kamery.md).

## Čo potrebujete
- Kameru v domácej sieti s RTSP alebo ONVIF a jej miestny účet, nie účet výrobcu na internete.
- Adresu kamery. Pevnú adresu jej nastavte v smerovači.
- Tabuľku pri vstupe, ktorá ľudí upozorní na kameru.

## Postup pre človeka
1. V kamere zapnite RTSP alebo ONVIF podľa výrobcu a pre Home Assistant vytvorte samostatný účet len na sledovanie.
2. **ONVIF:** Home Assistant kameru často ponúkne sám v časti Nastavenia, Zariadenia a služby. Potvrďte ju a zadajte účet.
3. **Len RTSP:** pridajte integráciu Generic Camera a zadajte adresu obrazu, napríklad `rtsp://192.0.2.61:554/stream1`. Meno a
   heslo zadajte do ich polí, nie do adresy.
4. Ďalej podľa [kamery.md](kamery.md): rola `kamery.zoznam`, `bin/domov modul zapni kamery` a `bin/domov sprav 09-moduly`.

## Postup pre agenta
- Smie: navrhnúť roly do profilu a na želanie človeka `bin/domov modul zapni kamery` a `bin/domov sprav 09-moduly`.
- Kameru nepridáva, účet kamery nepýta ani nevypisuje a obraz nečíta.
- Otáčanie, nahrávanie ani iné ovládanie kamery nespúšťa ([README.md](README.md), Bezpečnosť vo všetkých integráciách).

## Nastavenie v Redimo Domov
Kamera z Home Assistanta do roly `kamery.zoznam`. Batériovú kameru aj do `kamery.bateriove`. Snímač osoby, ak ho kamera cez ONVIF
ponúka, do `kamery.osoby` ([modul Kamery](../../jadro/moduly/kamery/NAVOD.md)). Adresa a účet kamery ostávajú v integrácii.

## Ako overíte, že to funguje
Obraz kamery v Home Assistante naskočí. `bin/domov over 09-moduly` nemá pri module kamery ✗.

## Časté chyby
- **Obraz nejde:** nesedí cesta za adresou. Každý výrobca ju má inú, nájdete ju v návode kamery.
- **Kamera sa po čase stratí:** zmenila adresu. Nastavte jej v smerovači pevnú adresu.
- **ONVIF sa nepripojí:** v kamere nesedí čas alebo je ONVIF vypnutý.

## Ako to odpojiť a vymazať
Postupujte podľa [kamery.md](kamery.md), potom integráciu kamery v Home Assistante zmažte a účet pre Home Assistant v kamere
odstráňte.

## Súkromie a čo odchádza von
Obraz ide len z kamery do Home Assistanta. Snímku v aplikácii ukáže dom len so súhlasom `obraz_kamery`, upozornenie na osobu len so
súhlasom `osoba_pri_dverach`. Obraz nedostane AI ani Redimo. Kamera sama môže komunikovať s výrobcom; ak to nechcete, zakážte jej
v smerovači prístup na internet. Kamera nemá snímať ulicu ani cudzí pozemok.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/generic/
- https://www.home-assistant.io/integrations/onvif/

## Overené
Modul Kamery prešiel s vymyslenými kamerami (testy). Skutočná kamera RTSP alebo ONVIF: zatiaľ neoverené na zariadení.
