# Vlastná meteostanica

## Na čo to je
Stanica na dvore alebo balkóne meria teplotu, vlhkosť, dážď, vietor a prípadne prach presne pri vašom dome. Dom jej údaje
uprednostní pred predpoveďou: výstraha pred mrazom a vetrom, „Mrzlo v noci?“, vetranie, závlaha a ochrana pred zamrznutím.
Stanicu Ecowitt pozná Home Assistant priamo, vlastnú zostavu s ESPHome tiež, iné cez MQTT ([mqtt.md](mqtt.md)).

## Čo potrebujete
- Stanicu, ktorá posiela údaje do domácej siete: Ecowitt s bránou, vlastnú zostavu s ESPHome, alebo inú s MQTT.
- Miesto v tieni, asi dva metre nad zemou, ďalej od steny a strechy. Zrážkomer a vetromer voľne, bez prekážok.

## Postup pre človeka
1. Ecowitt: v Home Assistante pridajte integráciu Ecowitt. Ukáže adresu a cestu; tie zadajte v aplikácii stanice ako vlastný
   server (Customized). ESPHome: pridajte zariadenie cez integráciu ESPHome.
2. Snímače zaraďte do oblasti Vonku alebo Záhrada.
3. Zapíšte roly do profilu (časť Nastavenie v Redimo Domov) a spustite `bin/domov sprav 09-moduly`.

## Postup pre agenta
- Smie: navrhnúť roly do profilu (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- Stanicu nenastavuje a odosielanie na verejné weby nezapína.

## Nastavenie v Redimo Domov
- `pocasie.teplota`, `pocasie.dazd`, `pocasie.zrazky`, `pocasie.vietor` a `pocasie.naraz`
  ([modul Počasie](../../jadro/moduly/pocasie/NAVOD.md)). **Dažďový snímač uveďte v `pocasie.dazd` vždy**, inak ho dom berie ako
  vodu na zemi.
- Prach PM2,5 do `vzduch.prach_vonku` ([modul Vzduch](../../jadro/moduly/vzduch/NAVOD.md)).
- Pre závlahu `zavlaha.dazd` a `zavlaha.pocasie` ([modul Závlaha](../../jadro/moduly/zavlaha/NAVOD.md)).

## Ako overíte, že to funguje
Opýtajte sa „Mrzlo v noci?“ alebo „Aký je vonku vzduch?“. Odpoveď má sedieť so stanicou.

## Časté chyby
- **Meranie staršie ako pol hodiny** dom nepoužije a vráti sa k predpovedi. Skontrolujte batériu a spojenie stanice.
- **Teplota je cez deň privysoká:** teplomer je na slnku. Dajte ho do tienidla.
- **Dom hlási vodu na zemi, keď prší:** dažďový snímač nie je v `pocasie.dazd`.

## Ako to odpojiť a vymazať
Vyberte roly z profilu, spustite `bin/domov sprav 09-moduly` a integráciu v Home Assistante zmažte. V stanici vymažte vlastný
server.

## Súkromie a čo odchádza von
Dom nič neposiela, údaje ostávajú v Home Assistante. Mnohé stanice vedia samy posielať merania na verejné weby (Weather
Underground, služba výrobcu). Tie spolu s meraním dostanú aj polohu stanice; ak to nechcete, vypnite to v aplikácii stanice.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/ecowitt/
- https://www.home-assistant.io/integrations/esphome/

## Overené
Ecowitt a ESPHome so skutočnou stanicou: zatiaľ neoverené na zariadení.
