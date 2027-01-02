# Kotol a kúrenie podľa izieb

## Na čo to je
Každá izba má vlastnú teplotu podľa času a podľa toho, či ste doma: termostatické hlavice na radiátoroch, termostaty podlahového
kúrenia alebo klimatizácie. Spoločný kotol dom zapne, len keď je v niektorej izbe chladnejšie, než má byť. Čo presne robí, opisuje
[modul Kúrenie](../../jadro/moduly/kurenie/NAVOD.md).

## Čo potrebujete
- V každej izbe termostat alebo hlavicu, ktorú Home Assistant pozná (Zigbee, Z-Wave, Wi-Fi), a snímač okna s druhom Okno.
- Pre kotol ovládanie, ktoré výrobca kotla pripúšťa: vstup pre izbový termostat (beznapäťový kontakt), OpenTherm alebo vlastný
  modul výrobcu.
- Odborníka na zapojenie kotla (nižšie).

## Postup pre človeka
1. Hlavice a termostaty pridajte v Home Assistante a zaraďte do izieb. Vlastný časový program v hlavici vypnite.
2. Kotol nechajte zapojiť odborníkovi. V Home Assistante má byť ako termostat alebo vypínač.
3. Kotol zapíšte do roly `kurenie.kotol`, hlavný teplomer do `kurenie.hlavny_teplomer` a vonkajší do `pocasie.teplota`.
4. Zapnite modul: `bin/domov modul zapni kurenie` a `bin/domov sprav 09-moduly`.
5. Teploty izieb si upravte v Home Assistante: Nastavenia, Zariadenia a služby, Pomocníci, napríklad „Teplota v spálni“.

**Bezpečnostné hranice:**
- Zariadenie v roli `kurenie.kotol` je pre dom vždy ohrev: hlas ani AI ho sami nezapnú a žiadosť čaká na potvrdenie človeka.
  Bojler, saunu a elektrický ohrievač zapíšte do `citlive.zariadenia` ako `ohrev`, ak to z mena nevidno.
- Izbové kúrenie drží dom v hraniciach `citlive.teplota` (na začiatku 7 až 26 °C) a pri mraze ho zapne na 7 °C
  ([PROFIL.md](../PROFIL.md#ochrana-pred-zamrznutím)).
- Vlastnú ochranu kotla proti zamrznutiu, havarijný termostat a poistky kotla nechajte zapnuté. Dom ich nenahrádza. Keď Home
  Assistant nebeží, kotol ostane tak, ako bol, a musí ho zastaviť jeho vlastná poistka.
- Cyklické spúšťanie kotla pri výpadku údajov je vypnuté. Správca ho smie povoliť až po posúdení kúrenárom:
  `bin/domov suhlas mraz_cykly ano`.
- Elektrické podlahové kúrenie a priamovýhrevné telesá sa nespínajú zásuvkou s meraním, len stykačom v rozvádzači.

**Odborník:** kotol pripája servisný technik kotla alebo kúrenár s oprávnením, výhradne na svorky a spôsobom, ktorý pripúšťa
návod výrobcu kotla. Do plynovej časti, odvodu spalín a poistiek nezasahuje nikto iný. Stykač a istenie elektrického kúrenia
navrhne a zapojí elektrikár s oprávnením. Obaja vám odovzdajú, ako sa kotol ovláda ručne, keď dom nebeží.

## Postup pre agenta
- Smie: navrhnúť roly do profilu (`bin/domov navrh-profilu`), na želanie človeka `bin/domov modul zapni kurenie` a
  `bin/domov sprav 09-moduly`.
- O súhlas `mraz_cykly` sa len opýta a pripomenie posúdenie kúrenárom. Odpoveď zapíše až po áno alebo nie správcu.
- Kotol, bojler a iný ohrev nikdy neovláda ([README.md](README.md), Bezpečnosť vo všetkých integráciách).

## Nastavenie v Redimo Domov
V `roly.json`: `termostat.hlavny`, `kurenie.kotol`, `kurenie.hlavny_teplomer`, `pocasie.teplota`; okno, ktoré smie ostať otvorené,
do `dom.nehlasit`. Hranice teploty sú v `domacnost.json`, časť `citlive.teplota`, limity izieb v `moduly/kurenie.json`.

## Ako overíte, že to funguje
Opýtajte sa „Koľko je v spálni stupňov?“ a „Prečo sa nekúri?“. Dom povie skutočný dôvod. `bin/domov over 09-moduly` nemá pri
module kúrenie ✗.

## Časté chyby
- **Izba sa neriadi:** termostat je vypnutý alebo nemá oblasť izby.
- **Hlavica mení teplotu sama:** má zapnutý vlastný program. Vypnite ho.
- **Kotol nereaguje:** zistite u odborníka, či sa kotol ovláda cez zapojený vstup, a skúste ho v Home Assistante zapnúť ručne.

## Ako to odpojiť a vymazať
`bin/domov modul vypni kurenie` a `bin/domov sprav 09-moduly`. Termostaty ostanú na poslednej teplote a **kotol ostane, ako bol,
preto ho potom skontrolujte.** Prepojenie s kotlom nechajte odpojiť odborníka.

## Súkromie a čo odchádza von
Dom nič neposiela, kúrenie ide bez internetu. Hlavice a termostaty ovládané cez účet výrobcu mu posielajú stav podľa jeho
podmienok. Súhlas `mraz_cykly` nič neposiela; je to bezpečnostná voľba, ktorú správca zapína až po posúdení kúrenárom.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/climate/
- https://www.home-assistant.io/integrations/opentherm_gw/

## Overené
Modul kúrenie prešiel v Home Assistante s vymyslenými zariadeniami ([NAVOD-AGENT.md](../NAVOD-AGENT.md), tabuľka modulov).
Skutočný kotol a hlavice: zatiaľ neoverené na zariadení.
