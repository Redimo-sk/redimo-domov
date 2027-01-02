# Aplikácia Home Assistant v telefóne

## Na čo to je
Bežná aplikácia Home Assistant v telefóne. Dom do nej posiela upozornenia a otázky na nové zariadenie. Cez ňu potvrdzujete
odomknutie, otvorenie brány, vypnutie alarmu, otvorenie vody a zapnutie ohrevu, o ktoré niekto požiadal hlasom, aj každú zmenu
členov domácnosti. Povely sa v nej dajú písať alebo hovoriť v časti Assist.

## Čo potrebujete
- Vlastný účet v Home Assistante pre každého člena, ktorý ju chce používať. Správca ho má z kroku `04-ha`.
- Telefón s Androidom alebo iPhone a aplikáciu Home Assistant z obchodu s aplikáciami.
- **Kde si vytvoríte prístup:** účet člena založí správca vo formulári Členovia ([CLENOVIA.md](../CLENOVIA.md)) alebo v Home
  Assistante, Nastavenia, Ľudia. Každý člen má vlastný účet, spoločný účet ani účet správcu nepožičiavajte.
- **Najmenšie oprávnenia:** člen nie je správca Home Assistanta, kým to nepotrebuje. Kto aplikáciu používa len doma, tomu správca
  zapne prihlásenie len z miestnej siete. Čo člen smie vidieť a ovládať, určuje formulár Členovia.
- **Kľúč zadávate sami:** heslo si člen zvolí a zadá sám, len v aplikácii. Nikomu ho nehovorí a do trezoru domácnosti ho nevkladá,
  tam sú len prístupy domu. Aplikácia si po prihlásení drží vlastný prístup v telefóne.
- **Cena:** aplikácia je bez poplatku. Prístup mimo domu je buď vlastné nastavenie siete, alebo predplatné Home Assistant Cloud
  podľa cenníka Nabu Casa.

## Postup pre človeka
1. Nainštalujte aplikáciu Home Assistant a otvorte ju na domácej Wi-Fi.
2. Zadajte domácu adresu Home Assistanta, napríklad `http://192.0.2.51`, a prihláste sa **vlastným** účtom.
3. Povoľte upozornenia.
4. Správca: v Home Assistante otvorte Nastavenia, Zariadenia a služby, Redimo Domov, Nastaviť, **Môj telefón na potvrdzovanie**,
   vyberte svoj telefón a potvrďte. Kým to neurobíte, dom si zapamätá prvý telefón, na ktorom niečo potvrdíte.
5. Ak chcete upozornenia aj bez internetu, zapnite v nastaveniach aplikácie miestne doručovanie upozornení pre domácu Wi-Fi.

## Postup pre agenta
- Agent aplikáciu nenainštaluje ani sa v nej neprihlási. Po kroku `04-ha` sa človeka opýta, či si ju nainštaluje.
- Smie: prečítať `bin/domov over 08-hlas` a povedať človeku, kto nemá čím potvrdzovať.
- Musí urobiť človek: prihlásenie, výber telefónu na potvrdzovanie a každé potvrdenie v telefóne.

## Nastavenie v Redimo Domov
V profile má mať každý člen v poli `pritomnost` svoju osobu z Home Assistanta (`person.…`), podľa nej dom nájde jeho účet a
telefón ([PROFIL.md](../PROFIL.md)). Kto smie potvrdzovať dvere, bránu a alarm, je v profile v časti `citlive`, pole
`potvrdzuju`. Členov a ich úlohy pridáva správca vo formulári Členovia ([CLENOVIA.md](../CLENOVIA.md)).

## Ako overíte, že to funguje
Povedzte alebo napíšte v Assist „otvor garáž“, ak máte v profile povolenú bránu. Do telefónu príde žiadosť s tlačidlami
Potvrdiť a Zamietnuť. Bez brány stačí, že príde otázka na nové zariadenie po jeho pridaní do Home Assistanta.

## Časté chyby
- **Žiadosť neprišla:** telefón nie je vybraný ako Môj telefón na potvrdzovanie, nemá povolené upozornenia, alebo ste mimo domu
  bez prístupu z internetu.
- **Potvrdzujete na spoločnom tablete:** dom si ho zapamätá ako telefón správcu. Zmeňte to v tom istom formulári.
- **Stratený telefón:** správca otvorí Členovia, človeka a Zabudnúť jeho telefón ([NAVOD-CLOVEK.md](../NAVOD-CLOVEK.md), Rodina a domy).

## Ako to odpojiť a vymazať
V aplikácii sa odhláste a odinštalujte ju. V Home Assistante zmažte zariadenie telefónu v časti Nastavenia, Zariadenia a služby,
Mobilná aplikácia. Správca potom vo formulári Členovia zvolí Zabudnúť jeho telefón.
- **Odvolanie prístupu:** správca v Home Assistante, Nastavenia, Ľudia, vypne členovi prihlásenie alebo ho odstráni. Člen sám vo
  svojom profile v Home Assistante, Zabezpečenie, zmaže prístup telefónu, ktorý už nepoužíva.

## Súkromie a čo odchádza von
Dom posiela do aplikácie len upozornenia a žiadosti. Keď nie ste na domácej Wi-Fi alebo nemáte miestne doručovanie, doručí ich
služba, ktorú na to používa aplikácia a výrobca vášho telefónu. Poloha telefónu a hlásenie príchodu idú do Home Assistanta, len
keď ich v aplikácii povolíte; dom ich využije až po súhlasoch `pritomnost_aplikacia` a `poloha`.

## Oficiálna dokumentácia
- https://companion.home-assistant.io/
- https://companion.home-assistant.io/docs/notifications/notification-local

## Overené
Potvrdenie dverí a alarmu na skutočnom telefóne prešlo pri skutočnej inštalácii, podrobný záznam nemáme ([README.md](../../README.md)).
Bránu, miestne doručovanie bez internetu a názvy ponúk aplikácie: zatiaľ neoverené na zariadení.
