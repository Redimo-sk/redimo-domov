# DLNA

## Na čo to je
DLNA je starší spôsob, ako v domácej sieti púšťať hudbu a video. Home Assistant vie púšťať na zariadeniach DLNA, napríklad na
televízoroch a zosilňovačoch, a prehliadať domáce servery DLNA s hudbou a filmami. Všetko ostáva v domácej sieti.

## Čo potrebujete
- Televízor, zosilňovač alebo reproduktor s DLNA v tej istej domácej sieti ako počítač, alebo domáci server DLNA.
- Zapnuté moduly, ktoré ho použijú, napríklad `hudba` alebo `tv`.

## Postup pre človeka
1. V zariadení zapnite DLNA alebo zdieľanie médií podľa výrobcu.
2. Home Assistant ho sám ponúkne v časti Nastavenia, Zariadenia a služby ako DLNA Digital Media Renderer alebo DLNA Digital Media
   Server. Potvrďte ho a zaraďte do izby (oblasti).
3. Zapíšte ho do profilu (časť Nastavenie v Redimo Domov) a spustite `bin/domov sprav 09-moduly`.

## Postup pre agenta
- Smie: navrhnúť doplnenie profilu (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- Skúšobný zvuk prehrá len so súhlasom človeka. V zariadení nič nezapína.

## Nastavenie v Redimo Domov
Reproduktor alebo zosilňovač do poľa `reproduktor` v `miestnosti.json` ([modul Hudba](../../jadro/moduly/hudba/NAVOD.md)).
Televízor do `tv.televizory`, len raz, aj keď ho Home Assistant pozná aj z inej integrácie
([modul Televízor](../../jadro/moduly/tv/NAVOD.md)). Server DLNA sa do profilu nezapisuje, jeho súbory nájdete v Home
Assistante v časti Médiá. Rola `filmy.kniznica` potrebuje prehrávač, nie server ([kniznica_filmov.md](kniznica_filmov.md)).

## Ako overíte, že to funguje
Povedzte „Pusti rádio“ v izbe so zariadením DLNA a potom „Zastav hudbu“.

## Časté chyby
- **Zariadenie je po zapnutí nedostupné:** mnohé zariadenia DLNA po vypnutí odpoja sieť. Zapnite ho iným spôsobom, pri
  televízore rolou `tv.zapnutie`.
- **Nehrá niektoré rádio:** zariadenie nepozná formát vysielania. Skúste inú stanicu.
- **Home Assistant ho nenájde:** zariadenie je v sieti pre hostí alebo má DLNA vypnuté.

## Ako to odpojiť a vymazať
Vyberte zariadenie z profilu, spustite `bin/domov sprav 09-moduly` a v Home Assistante zmažte jeho zariadenie.

## Súkromie a čo odchádza von
Nič. DLNA pracuje len v domácej sieti. Rádio si zariadenie sťahuje z internetu samo.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/dlna_dmr/
- https://www.home-assistant.io/integrations/dlna_dms/

## Overené
Moduly Hudba a Televízor so zariadením DLNA: zatiaľ neoverené na zariadení.
