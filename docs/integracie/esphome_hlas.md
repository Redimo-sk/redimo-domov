# Hlasová jednotka s ESPHome

## Na čo to je
ESPHome je program vo väčšine hlasových jednotiek pre Home Assistant, aj vo Voice Preview Edition, a v jednotkách, ktoré si
človek zostaví sám. Home Assistant sa s jednotkou spojí cez integráciu ESPHome. Čo jednotka v izbe robí a ako ju zaradíte do
profilu, opisuje [hlasova_jednotka.md](hlasova_jednotka.md). Tento návod dopĺňa len to, čo je špecifické pre ESPHome.

## Čo potrebujete
- Jednotku s programom ESPHome, ktorá má mikrofón a reproduktor a je určená ako hlasový asistent Home Assistanta.
- Domácu Wi-Fi, do ktorej jednotku pripojíte.
- Pri vlastnej zostave doplnok ESPHome Device Builder v Home Assistante alebo ESPHome na inom počítači.

## Postup pre človeka
1. Jednotku pripojte na Wi-Fi podľa pokynov výrobcu. Home Assistant ju potom sám ponúkne v časti Nastavenia, Zariadenia a
   služby ako nájdené zariadenie ESPHome. Potvrďte ju.
2. Keď si ju vypýta, zadajte kľúč šifrovania z nastavenia jednotky. Kľúč nikam nepíšte ani neposielajte, ostáva v Home
   Assistante a v jednotke.
3. Ďalej pokračujte podľa [hlasova_jednotka.md](hlasova_jednotka.md), od zaradenia do izby.
4. Nový program pre jednotku nahrajte, keď ho Home Assistant ponúkne pri zariadení. Počas nahrávania jednotka nepočúva.

## Postup pre agenta
- Smie: navrhnúť doplnenie profilu (`bin/domov navrh-profilu`), spustiť `bin/domov sprav 08-hlas` a `bin/domov sprav 09-moduly`.
- Nepridáva jednotku, nenahráva do nej program a nemení jej nastavenie v ESPHome. Kľúč šifrovania nepýta ani nečíta.
- Ak na ESPHome visí aj relé, ktoré spína zámok, bránu, alarm, ohrev alebo uzáver, toto zariadenie neovláda
  ([README.md](README.md), Bezpečnosť vo všetkých integráciách).

## Nastavenie v Redimo Domov
Rovnaké ako pri každej hlasovej jednotke: v `miestnosti.json` pole `satelit` ([hlasova_jednotka.md](hlasova_jednotka.md)). Dom
nastavenie ESPHome nečíta ani nemení.

## Ako overíte, že to funguje
`bin/domov sprav 08-hlas` vypíše pri jednotke budiace slovo. Povedzte ho a „Koľko je hodín?“. Jednotka odpovie.

## Časté chyby
- **Home Assistant jednotku neponúkne:** jednotka a počítač musia byť v tej istej domácej sieti. Niektoré smerovače oddeľujú
  zariadenia na Wi-Fi pre hostí.
- **Pýta si kľúč šifrovania:** je v nastavení jednotky, pri vlastnej zostave v jej súbore ESPHome.
- **Po nahratí programu nepočúva na svoje slovo:** budiace slovo sa vybralo znova; platí to, ktoré má jednotka zapnuté.

## Ako to odpojiť a vymazať
Postupujte podľa [hlasova_jednotka.md](hlasova_jednotka.md). Potom v Home Assistante zmažte zariadenie ESPHome a pri vlastnej
zostave aj jej záznam v ESPHome Device Builder. Pred darovaním jednotku vráťte do výrobného stavu podľa výrobcu.

## Súkromie a čo odchádza von
Jednotka posiela zvuk len Home Assistantu v domácej sieti. Ďalej platí to isté ako pri každej hlasovej jednotke: von ide zvuk len
so súhlasom `prepis_uctom`; súhlasy `pocuvanie_po_odpovedi` a `mlcanie` sú na začiatku vypnuté. Program jednotky sa sťahuje z
internetu, len keď ho nahrávate.

## Oficiálna dokumentácia
- https://esphome.io/
- https://www.home-assistant.io/integrations/esphome/
- https://www.home-assistant.io/voice_control/

## Overené
Dom pozná hlasové jednotky len cez Home Assistant, nie podľa programu v nich; budiace slovo a skúšobný zvuk prešli s
vymyslenými jednotkami (testy). Pridanie jednotky ESPHome, kľúč šifrovania a nahratie programu: zatiaľ neoverené na zariadení.
