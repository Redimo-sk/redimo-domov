# Kamery

## Na čo to je
Modul `kamery` napíše, keď niektorá kamera vyše hodiny nedáva obraz. Snímku v aplikácii a upozornenie na osobu pri dverách
zapnete samostatnými súhlasmi. Hlasové odpovede o ľuďoch a posielanie snímok správou sú v tejto verzii vypnuté.

## Čo potrebujete
- Kameru pripojenú v Home Assistante.
- Na stroji `ha` asi 4 GB pamäte navyše; pri viac kamerách aj výkon procesora ([POZIADAVKY.md](../POZIADAVKY.md)).
- Tabuľku pri vstupe, ktorá ľudí upozorní na kameru.

## Postup pre človeka
1. Pridajte kameru v Home Assistante podľa jeho pokynov.
2. Zapíšte ju do profilu ako `kamery.zoznam` (časť Nastavenie v Redimo Domov).
3. Zapnite modul `bin/domov modul zapni kamery` a spustite `bin/domov sprav 09-moduly`.
4. Ak chcete snímku v aplikácii: `bin/domov suhlas obraz_kamery ano`. Upozornenie na osobu: `bin/domov suhlas osoba_pri_dverach ano`.

## Postup pre agenta
- Smie: navrhnúť roly do profilu, `bin/domov modul zapni kamery` len na želanie človeka, `bin/domov sprav 09-moduly`.
- Obraz z kamier nečíta. O súhlasy `obraz_kamery` a `osoba_pri_dverach` sa len opýta.
- Na kamery sa návrh nového domu pýta sám, bez odpovede ostanú vypnuté.

## Nastavenie v Redimo Domov
V `roly.json`: `kamery.zoznam`, `kamery.bateriove`, `kamery.nehlasit`, `kamery.osoby` ([modul Kamery](../../jadro/moduly/kamery/NAVOD.md)).
V `domacnost.json`, časť `citlive`, pole `kamery` ostáva `false`, hlas kameru neovládne.

## Ako overíte, že to funguje
`bin/domov over 09-moduly` nemá pri module kamery ✗. Odpojte kameru na viac ako hodinu, príde správa do telefónov.

## Časté chyby
- **Správa o výpadku neprišla:** kamera musí byť nedostupná celú hodinu a nesmie byť v `kamery.nehlasit`.
- **V priečinku `/media/redimo_domov/kamery` je stále obrázok s výjavom:** dom sa nevie spojiť sám so sebou. Pozrite, či Home
  Assistant beží na adrese z profilu.

## Ako to odpojiť a vymazať
`bin/domov suhlas obraz_kamery nie` vypne aj upozornenie pri dverách. `bin/domov modul vypni kamery` a `bin/domov sprav 09-moduly`.
Staré snímky potom už nikto neprepíše: v Home Assistante otvorte Médiá, priečinok `redimo_domov`, `kamery`, a obrázky zmažte.
Kameru zmažete v Home Assistante.

## Súkromie a čo odchádza von
Obraz ani nič iné z kamier nedostane AI ani Redimo. Kto má účet v Home Assistante, vidí obraz priamo tam, preto účet nedávajte
hosťom ani na spoločný tablet. Kamera nemá snímať ulicu ani cudzí pozemok. Kamery cez účet výrobcu posielajú obraz výrobcovi podľa
jeho podmienok.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/camera/
- https://www.home-assistant.io/integrations/media_source/

## Overené
Modul prešiel v Home Assistante s vymyslenými zariadeniami. Skutočná kamera a mazanie snímok v ponuke Médiá: zatiaľ neoverené na
zariadení.
