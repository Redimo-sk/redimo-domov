# Televízory TCL

## Na čo to je
TCL predáva televízory s rôznymi systémami, preto nemajú jednu integráciu. Tento návod povie, ktorú použiť, aby dom televízor
ovládal hlasom cez modul `tv`.

## Čo potrebujete
- Televízor TCL v tej istej domácej sieti ako počítač.
- Vedieť, aký systém má: Google TV alebo Android TV, Roku TV, alebo iný. Nájdete to v nastavení televízora v časti o systéme.
- Zapnutý modul `tv`.

## Postup pre človeka
1. **Google TV alebo Android TV:** pridajte ho podľa [android_tv_remote.md](android_tv_remote.md). Zvuk a hlásenia naň
   pôjdu aj cez [google_cast.md](google_cast.md).
2. **Roku TV:** Home Assistant ho ponúkne ako Roku. Potvrďte ho.
3. **Iný systém:** skúste, či ho Home Assistant ponúkne ako DLNA ([dlna.md](dlna.md)). Vtedy vie dom väčšinou len hlasitosť a
   prehrávanie, nie zapnutie.
4. Zaraďte ho do izby (oblasti), zapíšte do profilu a spustite `bin/domov sprav 09-moduly`.

## Postup pre agenta
- Smie: zistiť z Home Assistanta, ako televízor pozná, navrhnúť doplnenie profilu (`bin/domov navrh-profilu`) a spustiť
  `bin/domov sprav 09-moduly`.
- Neinštaluje integrácie tretích strán a televízor sám nezapína.

## Nastavenie v Redimo Domov
Televízor do `tv.televizory` v `roly.json`, len raz. Keď ho Home Assistant pozná z viacerých integrácií, vyberte prehrávač, ktorý
vie zapnúť a nastaviť hlasitosť. Keď sa po vypnutí odpojí od siete, doplňte `tv.zapnutie`
([modul Televízor](../../jadro/moduly/tv/NAVOD.md)).

## Ako overíte, že to funguje
Povedzte „Zapni televízor“ a „Vypni televízor“. Dom povie, či to televízor splnil, a povie aj to, čo televízor nevie.

## Časté chyby
- **Nezapne sa:** v nastavení televízora zapnite zapnutie cez sieť alebo rýchly štart. Inak treba `tv.zapnutie`.
- **Hlasitosť skáče hore-dole:** ten istý televízor je v zozname dvakrát.
- **„Televízor ho nepotvrdil“:** povel odišiel, ale televízor nezmenil stav. Pozrite, či je na sieti.

## Ako to odpojiť a vymazať
Vyberte televízor z profilu, spustite `bin/domov sprav 09-moduly` a v Home Assistante zmažte jeho integráciu.

## Súkromie a čo odchádza von
Dom posiela televízoru povely v domácej sieti. Súhlas `tv_pozeranie` dovolí domu rozlíšiť prestávku pri filme; stav ostáva doma.
Televízor sám komunikuje s TCL a s výrobcom svojho systému podľa ich podmienok; zber údajov o sledovaní vypnete v jeho nastavení.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/androidtv_remote/
- https://www.home-assistant.io/integrations/roku/
- https://www.home-assistant.io/integrations/dlna_dmr/

## Overené
Modul Televízor prešiel s vymyslenými televízormi (testy). Skutočný televízor TCL s ktorýmkoľvek systémom: zatiaľ neoverené na
zariadení.
