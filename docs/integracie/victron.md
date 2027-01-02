# Solárna elektráreň Victron

## Na čo to je
Výroba zo solárnych panelov, stav batérie, odber zo siete a dodávka do nej z riadiaceho zariadenia Victron GX (Cerbo GX, Venus OS).
Home Assistant ich číta v domácej sieti cez Modbus TCP alebo MQTT zariadenia GX. Dom ich používa len na čítanie: spotreba domu,
nočná spotreba a prehľad energií v Home Assistante.

## Čo potrebujete
- Elektráreň s riadiacim zariadením Victron GX v domácej sieti a jeho pevnú adresu v smerovači.
- V GX zapnutý Modbus TCP alebo MQTT (Nastavenia, Služby), podľa toho, ktorou cestou pôjdete.
- Pri Modbus TCP zoznam registrov od Victronu, pri pohodlnejšej ceste komunitnú integráciu Victron GX cez HACS.

## Postup pre človeka
1. V GX zapnite Modbus TCP alebo MQTT len pre domácu sieť.
2. V Home Assistante pridajte čítanie: integráciu Modbus s registrami z dokumentácie Victronu, alebo komunitnú integráciu.
   V komunitnej integrácii nechajte **len čítanie**, zápis nastavení nezapínajte.
3. Elektromer odberu zo siete zapíšte do roly `spotreba.elektromer` a spustite `bin/domov sprav 09-moduly`.
4. V Home Assistante v časti Energia nastavte výrobu, batériu a sieť.

**Bezpečnostné hranice:** dom do elektrárne nikdy nezapisuje: nemení nabíjanie, vybíjanie, dodávku do siete ani režim
meniča. Zápis cez Modbus alebo MQTT môže batériu poškodiť alebo vypnúť zálohované napájanie. Záložné obvody, prepínanie pri
výpadku siete a ochrany zostávajú v zariadení Victron, nie v Home Assistante.

**Odborník:** elektráreň, batériu a jej nastavenie zapája a mení len elektrikár s oprávnením, ktorý ju montoval, podľa
podmienok distribučnej spoločnosti. Zmenu nastavenia GX, ktorú Home Assistant potrebuje (zapnutie Modbus TCP alebo MQTT), si
nechajte potvrdiť od neho.

## Postup pre agenta
- Smie: navrhnúť rolu `spotreba.elektromer` (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- GX ani integráciu nenastavuje, do elektrárne nezapisuje a automatizáciu, ktorá do nej zapisuje, nenavrhne.
- Zámky, brány, alarm, uzávery, kotol a ohrev neovláda ([README.md](README.md), Bezpečnosť vo všetkých integráciách).

## Nastavenie v Redimo Domov
`spotreba.elektromer` je elektromer celého domu v kWh ([modul Dohľad](../../jadro/moduly/dohlad/NAVOD.md)). Výrobu a batériu dom v
tejto verzii nepoužíva, sú len v Home Assistante.

## Ako overíte, že to funguje
V Home Assistante v časti Energia vidíte výrobu a odber za dnešok. `bin/domov over 09-moduly` nemá pri module dohľad ✗.

## Časté chyby
- **Hodnoty sú stonásobne veľké alebo malé:** register má mierku. Nastavte ju podľa dokumentácie Victronu.
- **Integrácia sa nepripojí:** Modbus TCP alebo MQTT v GX nie je zapnutý, alebo sa zmenila adresa.
- **Energia počíta odber dvakrát:** ten istý elektromer je v nej z Victronu aj zo samostatného merača. Nechajte jeden.

## Ako to odpojiť a vymazať
Vyberte rolu z profilu, spustite `bin/domov sprav 09-moduly` a integráciu v Home Assistante zmažte. Modbus TCP alebo MQTT v GX
vypnite.

## Súkromie a čo odchádza von
Čítanie ide len v domácej sieti. Portál Victron VRM dostáva údaje elektrárne, ak ho máte v GX zapnutý, podľa podmienok
Victronu; Redimo Domov ho nepotrebuje a nič doň neposiela.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/modbus/
- https://www.victronenergy.com/live/ccgx:modbustcp_faq
- https://www.home-assistant.io/docs/energy/

## Overené
Čítanie zo skutočného zariadenia Victron GX: zatiaľ neoverené na zariadení.
