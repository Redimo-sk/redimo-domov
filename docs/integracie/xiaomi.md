# Xiaomi

## Na čo to je
Čističky vzduchu, zvlhčovače, vysávače, svetlá a teplomery Xiaomi, Mi a Aqara. Home Assistant ich pozná cez viac integrácií:
teplomery a snímače na Bluetooth cez Xiaomi BLE bez účtu, zariadenia na Wi-Fi cez Xiaomi Miio s kľúčom zariadenia z účtu Xiaomi,
a cez integráciu Xiaomi Home od výrobcu, ktorá ide cez cloud Xiaomi a inštaluje sa cez HACS. Snímače Aqara na Zigbee pridáte
podľa [zigbee.md](zigbee.md).

## Čo potrebujete
- Zariadenia pridané v aplikácii Xiaomi Home (Mi Home) a jej účet, pri Bluetooth snímačoch stačí Bluetooth v dosahu stroja `ha`.
- Pri Xiaomi Home HACS v Home Assistante.
- Pevnú adresu zariadení na Wi-Fi v smerovači.

## Postup pre človeka
1. Teplomery a snímače na Bluetooth Home Assistant zvyčajne nájde sám cez Xiaomi BLE. Potvrďte ich a zaraďte do izieb.
2. Zariadenia na Wi-Fi pridajte cez Xiaomi Miio. Prihlásite sa účtom Xiaomi a Home Assistant si raz stiahne kľúč zariadenia; potom
   ho ovláda v domácej sieti.
3. Zariadenie, ktoré Miio nepodporuje, pridajte cez integráciu Xiaomi Home podľa návodu výrobcu.
4. Zapíšte roly do profilu a spustite `bin/domov sprav 09-moduly`.

## Postup pre agenta
- Smie: navrhnúť doplnenie profilu (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- Integrácie nepridáva, účet Xiaomi ani kľúč zariadenia nepýta a nečíta.
- Zámky, brány, alarm, uzávery, kotol a ohrev neovláda ([README.md](README.md), Bezpečnosť vo všetkých integráciách).

## Nastavenie v Redimo Domov
- Čističky do `vzduch.cisticky`, filter do `vzduch.filter` ([modul Vzduch](../../jadro/moduly/vzduch/NAVOD.md)). Vlhkomery netreba
  zapisovať, platia všetky v miestnosti.
- Vysávač do `spotrebice.vysavac` ([modul Spotrebiče](../../jadro/moduly/spotrebice/NAVOD.md)).
- Ohrievač Xiaomi patrí do `citlive.zariadenia` ako `ohrev`, ak to z jeho mena nevidno.

## Ako overíte, že to funguje
Opýtajte sa „Aký je tu vzduch?“ alebo povedzte „Zapni čističku.“

## Časté chyby
- **Miio hlási chybný kľúč:** zariadenie ste znova spárovali. Integráciu pri ňom nastavte znova.
- **Teplomer na Bluetooth sa neozýva:** je ďaleko od stroja `ha`. Pomôže proxy Bluetooth s ESPHome bližšie k nemu.
- **Zariadenie je raz vo viacerých integráciách:** do profilu dajte len jednu jeho entitu.

## Ako to odpojiť a vymazať
Vyberte zariadenia z profilu, spustite `bin/domov sprav 09-moduly` a integrácie v Home Assistante zmažte. Zariadenia a mapy
vysávača zmažete v aplikácii Xiaomi Home.

## Súkromie a čo odchádza von
Xiaomi BLE a Miio ovládajú zariadenia v domácej sieti. Zariadenia samy a integrácia Xiaomi Home komunikujú s cloudom Xiaomi podľa
jeho podmienok; vysávač tam môže posielať aj mapu bytu. Dom Xiaomi nič neposiela.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/xiaomi_ble/
- https://www.home-assistant.io/integrations/xiaomi_miio/
- https://github.com/XiaoMi/ha_xiaomi_home

## Overené
Xiaomi BLE, Miio aj Xiaomi Home so skutočnými zariadeniami: zatiaľ neoverené na zariadení.
