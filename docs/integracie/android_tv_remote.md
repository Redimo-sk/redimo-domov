# Android TV Remote

## Na čo to je
Televízory a prijímače s Google TV alebo Android TV ovláda Home Assistant cez integráciu Android TV Remote, ako diaľkovým
ovládačom: zapne a vypne ich, mení hlasitosť a spúšťa aplikácie. Všetko ide v domácej sieti. S modulom `tv` ich ovládate
hlasom.

## Čo potrebujete
- Televízor alebo prijímač s Google TV alebo Android TV v tej istej domácej sieti ako počítač.
- Diaľkový ovládač a obrazovku televízora pri párovaní.
- Zapnutý modul `tv`.

## Postup pre človeka
1. Zapnite televízor. Home Assistant ho sám ponúkne v časti Nastavenia, Zariadenia a služby ako Android TV Remote.
2. Potvrďte ho a zadajte kód, ktorý televízor ukáže na obrazovke.
3. Zaraďte ho do izby (oblasti), v ktorej stojí, rovnakej ako hlasová jednotka.
4. Zapíšte ho do profilu (časť Nastavenie v Redimo Domov) a spustite `bin/domov sprav 09-moduly`.

## Postup pre agenta
- Smie: navrhnúť doplnenie profilu (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- Párovanie urobí človek, lebo kód vidí len on na televízore. Televízor sám nezapína.

## Nastavenie v Redimo Domov
Televízor do `tv.televizory` v `roly.json`, len raz, aj keď ho Home Assistant pozná aj z Google Cast. Vyberte ten prehrávač,
ktorý vie zapnúť a nastaviť hlasitosť ([modul Televízor](../../jadro/moduly/tv/NAVOD.md)). Pri hlavnom televízore s knižnicou
filmov pozrite aj [kniznica_filmov.md](kniznica_filmov.md).

## Ako overíte, že to funguje
Povedzte „Zapni televízor“, „Stíš televízor“ a „Vypni televízor“. Dom povie, či to televízor splnil.

## Časté chyby
- **Nezapne sa:** v televízore povoľte zapnutie cez sieť alebo rýchly štart. Ak to nemá, treba rolu `tv.zapnutie`.
- **Hlasitosť skáče hore-dole:** televízor je v `tv.televizory` dvakrát, raz z Android TV Remote a raz z Google Cast.
- **Párovanie zlyhá:** kód platí krátko. Začnite znova a zadajte ho hneď.

## Ako to odpojiť a vymazať
Vyberte televízor z profilu, spustite `bin/domov sprav 09-moduly` a v Home Assistante zmažte integráciu. Spárovanie zrušíte aj v
nastavení televízora.

## Súkromie a čo odchádza von
Dom posiela televízoru povely v domácej sieti. Súhlas `tv_pozeranie` dovolí domu rozlíšiť prestávku pri filme; stav ostáva doma
bez názvu filmu. Televízor sám komunikuje s výrobcom a Googlom podľa ich podmienok.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/androidtv_remote/

## Overené
Modul Televízor prešiel s vymyslenými televízormi (testy). Párovanie a zapnutie skutočného televízora: zatiaľ neoverené na
zariadení.
