# Prepojenie so správou budovy

## Na čo to je
V bytovom dome alebo novostavbe môže byť spoločný systém budovy: KNX, Modbus alebo ústredňa správcu, ktorá riadi kúrenie,
vetranie, žalúzie a merače bytov. Home Assistant z neho vie čítať a so súhlasom správcu budovy ovládať to, čo patrí vášmu bytu.
Dom tak pozná teplotu, okná a spotrebu bytu aj bez vlastných snímačov.

## Čo potrebujete
- Písomný súhlas správcu budovy a od neho alebo od integrátora systému: rozhranie (napríklad IP rozhranie KNX alebo Modbus TCP),
  zoznam adries a registrov **len vášho bytu** a čo z nich smiete meniť.
- Integráciu KNX alebo Modbus v Home Assistante.

## Postup pre človeka
1. Dohodnite sa so správcom budovy, čo smiete čítať a meniť. Bez jeho súhlasu sa na systém budovy nepripájajte.
2. V Home Assistante pridajte integráciu KNX alebo Modbus podľa údajov od integrátora. Zariadenia spoločných priestorov a iných
   bytov nepridávajte.
3. Entity zaraďte do izieb bytu, zapíšte roly do profilu a spustite `bin/domov sprav 09-moduly`.

**Bezpečnostné hranice:** spoločný kotol, výmenníkovú stanicu, vetranie celej budovy, výťah, požiarnu signalizáciu, odvod dymu,
vstupné dvere a bránu budovy dom neovláda, len číta, ak to správca dovolí. Kúrenie bytu môže dom meniť len v rozsahu, ktorý
integrátor sprístupnil, a v hraniciach `citlive.teplota`. Vstupné dvere a bránu budovy, ak ich správca sprístupní, zapíšte do
`citlive.zariadenia` ako `brany` alebo `zamky`; otvorenie potom vždy čaká na potvrdenie človeka.

**Odborník:** rozhranie do systému budovy pripája a adresy určuje integrátor systému alebo technik správcu budovy. Do zapojenia,
napájania a programu systému nezasahuje nikto iný.

## Postup pre agenta
- Smie: navrhnúť roly do profilu (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- Na systém budovy sa nepripája, adresy nehľadá a nič doň nezapisuje.
- Zámky, brány, alarm, uzávery, kotol a ohrev neovláda ([README.md](README.md), Bezpečnosť vo všetkých integráciách).

## Nastavenie v Redimo Domov
Roly ako pri [zariadenia.md](zariadenia.md), napríklad `termostat.hlavny`, `spotreba.elektromer` alebo `spotreba.vodomer`.
Spoločný kotol budovy do `kurenie.kotol` nepatrí, ten dom nespína.

## Ako overíte, že to funguje
Opýtajte sa „Koľko je v obývačke stupňov?“. Odpoveď má sedieť s údajom systému budovy.

## Časté chyby
- **Hodnoty sú nezmyselné:** nesedí typ alebo mierka adresy. Overte ich u integrátora.
- **Povel nemá účinok:** adresa je len na čítanie alebo ju systém budovy prepíše. Tak to má byť, pýtajte sa správcu.
- **Home Assistant vidí zariadenia iných bytov:** odstráňte ich a povedzte to správcovi budovy.

## Ako to odpojiť a vymazať
Vyberte roly z profilu, spustite `bin/domov sprav 09-moduly` a integráciu v Home Assistante zmažte. Správcovi budovy oznámte, že
rozhranie už nepoužívate.

## Súkromie a čo odchádza von
Redimo Domov do systému budovy ani správcovi nič neposiela; v tejto verzii na to nemá súhlas ani funkciu. Systém budovy však sám
vidí, čo v byte meria a čo v ňom meníte, podľa zmluvy so správcom.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/knx/
- https://www.home-assistant.io/integrations/modbus/

## Overené
Pripojenie na skutočný systém budovy: zatiaľ neoverené na zariadení.
