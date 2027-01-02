# Ping a smerovač ako zdroj prítomnosti

## Na čo to je
Home Assistant vie zistiť, či je telefón doma, aj bez aplikácie: integráciou Ping (telefón odpovedá na adrese v domácej sieti)
alebo integráciou smerovača, ktorý vie povedať, ktoré zariadenia sú pripojené (napríklad FRITZ!Box, ASUSWRT, UniFi). Taký zdroj sa
pridá k osobe člena. Moduly Odchod a príchod, Kúrenie a Spotrebiče sa potom riadia tým, či je niekto doma.

Dom má na to vlastný zdroj, modul `pritomnost` ([pritomnost_siet.md](pritomnost_siet.md)): člen si telefón vyberie sám a dom
nevidí iné zariadenia siete. Je to odporúčaná cesta. Ping a smerovač použite, len keď vlastný zdroj nestačí.

## Čo potrebujete
- Súhlas člena, ktorého telefón sa bude sledovať. Za iného člena to nerozhoduje nikto, ani správca.
- Pevnú adresu telefónu v smerovači a vypnutú meniacu sa súkromnú adresu telefónu pre domácu Wi-Fi.
- Pri smerovači jeho integráciu v Home Assistante a účet v smerovači len na čítanie, ak ho smerovač vie.

## Postup pre človeka
1. Člen povie, že chce. Pri vlastnom zdroji domu namiesto toho správca zapne `bin/domov suhlas pritomnost ano` a člen si vyberie
   telefón sám ([pritomnost_siet.md](pritomnost_siet.md)).
2. Ping: v Home Assistante pridajte integráciu Ping s adresou telefónu. Smerovač: pridajte integráciu smerovača a v jej nastavení
   nechajte sledovať **len telefón tohto člena**, nové zariadenia nesledujte.
3. V Home Assistante otvorte Nastavenia, Ľudia, osobu člena a pridajte k nej nový sledovač.
4. Osoba člena (`person.…`) má byť v profile v poli `pritomnost`.

**Bezpečnostné hranice:** prítomnosť telefónu nikdy nestačí na odomknutie, otvorenie brány ani vypnutie alarmu; tie vždy čakajú
na potvrdenie človeka. Spiaci telefón sa na chvíľu odpojí; sledovač, ktorý hlási „preč“ hneď, vypne kúrenie na úsporné alebo
pustí vysávač, hoci je člen doma. Pri Ping nastavte v integrácii dlhší čas, kým sa telefón považuje za preč.

## Postup pre agenta
- Smie: opýtať sa správcu na súhlas `pritomnost` a jeho odpoveď zapísať `bin/domov suhlas pritomnost ano` alebo `nie`.
- Integráciu Ping ani smerovača nepridáva, zoznam zariadení siete nečíta a sledovač k osobe nepridáva.

## Nastavenie v Redimo Domov
V profile je v poli `pritomnost` osoba člena, nie sledovač. Home Assistant spojí všetky zdroje osoby sám
([MODULY.md](../MODULY.md#kto-je-doma-podľa-domácej-siete), Router cez integráciu Home Assistanta).

## Ako overíte, že to funguje
Člen odíde s telefónom a po chvíli je jeho osoba v Home Assistante preč. Opýtajte sa „Kto je doma?“.

## Časté chyby
- **Člen je doma, ale osoba je preč:** telefón spí a na Ping neodpovedá. Predĺžte čas v integrácii alebo použite modul
  `pritomnost`, ktorý s tým počíta.
- **Telefón si zmenil adresu:** má zapnutú meniacu sa súkromnú adresu. Vypnite ju pre domácu Wi-Fi.
- **Smerovač pridal desiatky sledovačov:** v integrácii vypnite sledovanie nových zariadení a nepotrebné zmažte.

## Ako to odpojiť a vymazať
Odoberte sledovač z osoby člena, integráciu Ping alebo smerovača v Home Assistante zmažte. Vlastný zdroj domu vypne
`bin/domov suhlas pritomnost nie`. Stará história polohy ostáva v Home Assistante ako pri každej osobe, zvyčajne desať dní.

## Súkromie a čo odchádza von
Nič neodchádza, Ping aj smerovač pracujú v domácej sieti. Integrácia smerovača však vidí **všetky** zariadenia v sieti, aj
hostí; preto sledujte len vybrané telefóny a účet do smerovača dajte len správcovi. Súhlas `pritomnost` zapína len vlastný zdroj
domu. Sledovač z Ping alebo smerovača pridáva k osobe človek v Home Assistante a súhlas domu ho nevypne; preto ho pridávajte len
so súhlasom člena a odoberte ho hneď, keď ho člen nechce.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/ping/
- https://www.home-assistant.io/integrations/device_tracker/
- https://www.home-assistant.io/integrations/person/

## Overené
Ping a integrácia smerovača ako zdroj osoby: zatiaľ neoverené na zariadení.
