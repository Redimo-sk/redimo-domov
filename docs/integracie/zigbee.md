# Zigbee a snímače

## Na čo to je
Zigbee je miestna rádiová sieť pre snímače a spínače: dvere a okná, pohyb, teplota a vlhkosť, voda, dym, tlačidlá, žiarovky,
zásuvky a hlavice. Ide bez internetu a bez účtu výrobcu. Home Assistant ju riadi cez vlastnú integráciu ZHA, alebo cez
Zigbee2MQTT, ktorý posiela správy do Mosquitta ([mqtt.md](mqtt.md)).

## Čo potrebujete
- Prijímač Zigbee, ktorý Home Assistant podporuje, na USB stroja `ha` alebo na sieti. USB prijímač dajte na predlžovací kábel,
  ďalej od počítača.
- Snímače a zariadenia Zigbee. Zásuvky a žiarovky na sieti 230 V sieť posilňujú, snímače na batériu nie.
- Pri Zigbee2MQTT jeho doplnok v Home Assistante.

## Postup pre človeka
1. Pripojte prijímač. Pri USB ho v Proxmoxe priraďte stroju `ha` (Hardware, Add, USB Device).
2. V Home Assistante pridajte integráciu ZHA a vyberte prijímač. Kto chce Zigbee2MQTT, postupuje podľa jeho návodu; ZHA a
   Zigbee2MQTT naraz na jednom prijímači nejdú.
3. Zvoľte Pridať zariadenie a snímač uveďte do párovania podľa jeho návodu, zvyčajne podržaním tlačidla.
4. Zaraďte snímač do izby a skontrolujte mu v Home Assistante druh (okno, dvere, voda, dym, plyn). Dom sa do piatich minút opýta
   na miestnosť, snímače vody, dymu, plynu a okien podľa druhu nájde sám.
5. Spustite `bin/domov sprav 09-moduly`.

**Bezpečnostné hranice:** snímač dymu, plynu alebo oxidu uhoľnatého na Zigbee je len doplnkové upozornenie
([modul Dohľad](../../jadro/moduly/dohlad/NAVOD.md)); samostatné certifikované hlásiče majte vždy. Pri úniku plynu dom sám nič
nespína, ani uzáver, ani svetlá. Zámok, ventil a relé na ohrev na Zigbee sú citlivé ako pri každej inej integrácii. Dažďový snímač
zapíšte do `pocasie.dazd`, inak ho dom berie ako vodu na zemi.

**Odborník:** zabudované spínače a relé do krabíc a rozvádzača zapája elektrikár s oprávnením, motorový uzáver vody inštalatér.
Hlásič plynu umiestňuje podľa návodu výrobcu a druhu plynu (zemný plyn hore, propán dole).

## Postup pre agenta
- Smie: prečítať zariadenia ([NAVOD-AGENT.md](../NAVOD-AGENT.md), Označenia zariadení), navrhnúť roly
  (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- Prijímač nepriraďuje, párovanie nespúšťa a zariadenia nemaže.
- Zámky, brány, alarm, uzávery, kotol a ohrev neovláda ([README.md](README.md), Bezpečnosť vo všetkých integráciách).

## Nastavenie v Redimo Domov
Snímače s druhom netreba zapisovať. Roly podľa modulov, napríklad `svetla.pohyb_kuchyna`, `dvere.vchod`, `pocasie.dazd`,
`chladenie.mraznicka` alebo `voda.uzaver` ([zariadenia.md](zariadenia.md)).

## Ako overíte, že to funguje
Otvorte okno so snímačom a opýtajte sa „Je otvorené okno?“. Navlhčite snímač vody, dom sa musí ozvať.

## Časté chyby
- **Snímač sa nespáruje:** je ďaleko. Párujte ho pri prijímači a potom ho odneste, alebo pridajte zásuvku Zigbee medzi ne.
- **Prijímač zlyháva:** ruší ho USB 3 alebo Wi-Fi. Dajte ho na predlžovací kábel.
- **Snímač na batériu sa dlho neozýva:** dom to povie v dennej správe. Vymeňte batériu.

## Ako to odpojiť a vymazať
Vyberte roly z profilu, spustite `bin/domov sprav 09-moduly` a zariadenie v ZHA alebo Zigbee2MQTT odstráňte. Snímač potom
obnovte do výrobných nastavení podľa jeho návodu.

## Súkromie a čo odchádza von
Nič. Zigbee ide len medzi zariadeniami a prijímačom, bez internetu. Snímače pohybu a dverí prezrádzajú, kto sa kde pohybuje;
ostávajú v Home Assistante a dom ich nikam neposiela.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/zha/
- https://www.zigbee2mqtt.io/

## Overené
ZHA a Zigbee2MQTT so skutočným prijímačom a snímačmi: zatiaľ neoverené na zariadení.
