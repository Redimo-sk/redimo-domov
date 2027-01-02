# Miestne rozpoznanie a hlas cez Wyoming

## Na čo to je
Wyoming je spôsob, akým Home Assistant hovorí s programami na prepis reči, hlas a budiace slovo. Cez neho bežia aj doplnky
Whisper a Piper, ktoré dom nastaví sám ([miestny_hlas.md](miestny_hlas.md)). Tento návod je pre domácnosť, ktorá chce prepis
alebo hlas z iného počítača v domácej sieti, napríklad silnejšieho s grafickou kartou.

## Čo potrebujete
- Hotový krok `08-hlas`, teda fungujúci miestny prepis a hlas.
- Voliteľne ďalší počítač v domácej sieti s programom, ktorý hovorí cez Wyoming, a jeho adresu a port.

## Postup pre človeka
1. Na druhom počítači spustite program na prepis alebo hlas podľa jeho návodu. Nechajte ho len v domácej sieti.
2. V Home Assistante pridajte integráciu Wyoming Protocol a zadajte adresu a port, napríklad `192.0.2.30` a `10300`.
3. V Home Assistante v časti Hlasoví asistenti vyberte pri slovenskej asistentke nový prepis alebo hlas.
4. Spustite `bin/domov over 08-hlas`.

## Postup pre agenta
- Smie: `bin/domov over 08-hlas` a `bin/domov sprav 08-hlas`.
- Druhý počítač nepripája a asistentke nemení prepis ani hlas. Nikdy nenastaví server Wyoming mimo domácej siete.
- Musí urobiť človek: spustenie programu na druhom počítači a výber v Home Assistante.

## Nastavenie v Redimo Domov
Nič sa nezapisuje. Doplnky Whisper a Piper ostávajú, aj keď pridáte ďalšie servery Wyoming. Prepis alebo hlas, ktorý si
domácnosť sama vyberie pri asistentke, dom nechá tak; bez výberu platí miestny. Voľbu prepisu cez účet AI opisuje
[ucty_ai.md](ucty_ai.md).

## Ako overíte, že to funguje
V aplikácii Home Assistant otvorte Assist a povedzte „Koľko je hodín?“. Asistentka odpovie a v Home Assistante pri nej vidíte
prepis alebo hlas z druhého počítača.

## Časté chyby
- **Integrácia sa nepripojí:** program na druhom počítači nebeží, počúva na inom porte alebo ho blokuje brána firewall.
- **Hlasové povely prestali fungovať:** druhý počítač je vypnutý. Vyberte pri asistentke miestny prepis alebo počítač zapnite.
- **Zle rozumie slovenčine:** program musí mať jazyk nastavený na slovenčinu a model, ktorý ju pozná.

## Ako to odpojiť a vymazať
V Home Assistante vyberte pri asistentke znova miestny prepis a hlas a integráciu Wyoming pre druhý počítač zmažte. Doplnky Whisper
a Piper nemažte, vráti ich `bin/domov sprav 08-hlas`.

## Súkromie a čo odchádza von
Zvuk povelov a text odpovedí dostane druhý počítač v domácej sieti. Von nejde nič, kým server stojí doma. Server na internete by
dostal zvuk každého povelu, preto ho nepoužívajte; na prepis mimo domu slúži len súhlas `prepis_uctom` ([ucty_ai.md](ucty_ai.md)).

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/wyoming/
- https://github.com/rhasspy/wyoming

## Overené
Doplnky Whisper a Piper cez Wyoming prešli krokom `08-hlas` na virtuálnom počítači a dom nenahradí vlastné servery Wyoming
domácnosti (testy). Server Wyoming na inom počítači: zatiaľ neoverené na zariadení.
