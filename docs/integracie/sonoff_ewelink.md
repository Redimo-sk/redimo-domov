# Sonoff a eWeLink

## Na čo to je
Vypínače, relé, zásuvky a snímače Sonoff, ktoré nastavujete v aplikácii eWeLink. Do Home Assistanta sa dostanú tromi cestami:
snímače a vypínače Sonoff na Zigbee cez [zigbee.md](zigbee.md), zariadenia na Wi-Fi cez komunitnú integráciu Sonoff LAN (HACS),
ktorá ich ovláda v domácej sieti aj cez cloud eWeLink, alebo po nahratí vlastného programu (ESPHome, Tasmota) bez cloudu.

## Čo potrebujete
- Zariadenia pridané v aplikácii eWeLink a jej účet, pri Zigbee len prijímač Zigbee.
- Pri Sonoff LAN HACS v Home Assistante.
- Pevnú adresu zariadení v smerovači.

## Postup pre človeka
1. Zariadenia na Zigbee pridajte podľa [zigbee.md](zigbee.md) a eWeLink pri nich netreba.
2. Pri zariadeniach na Wi-Fi nainštalujte cez HACS Sonoff LAN a prihláste sa účtom eWeLink podľa jej návodu. V jej nastavení
   zvoľte miestny režim, ak ho zariadenie podporuje.
3. Zariadenia zaraďte do izieb a spustite `bin/domov sprav 09-moduly`.

**Bezpečnostné hranice:** relé Sonoff s bojlerom, kotlom, ohrievačom, bránou alebo ventilom zapíšte do `citlive.zariadenia` v
`domacnost.json`. Zariadenia s vlastným časovým plánom v eWeLink majú plán buď tam, alebo v dome, nie na oboch miestach; inak
ohrev zapne plán v aplikácii bez potvrdenia. Pri relé, ktoré po výpadku prúdu zapína samo, nastavte v eWeLink stav po zapnutí
na vypnuté.

**Odborník:** relé do krabice vypínača, rozvádzača alebo pohonu brány zapája elektrikár s oprávnením. Nahratie vlastného programu
cez sériový port robí len ten, kto vie pracovať so zariadením odpojeným od siete 230 V.

## Postup pre agenta
- Smie: navrhnúť doplnenie profilu (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- HACS ani Sonoff LAN neinštaluje, účet eWeLink nepýta a program do zariadení nenahráva.
- Zámky, brány, alarm, uzávery, kotol a ohrev neovláda ([README.md](README.md), Bezpečnosť vo všetkých integráciách).

## Nastavenie v Redimo Domov
Rovnako ako pri [zariadenia.md](zariadenia.md). Relé, z ktorého mena nevidno, čo spína, zapíšte do `citlive.zariadenia` ako
`ohrev`, `brany`, `ventily` alebo `bezne`.

## Ako overíte, že to funguje
Povedzte „Zapni svetlo v kuchyni.“ Pri miestnom režime to ide aj s odpojeným internetom.

## Časté chyby
- **Zariadenie ide len s internetom:** nemá miestny režim alebo je v inej podsieti. Pozrite nastavenie Sonoff LAN.
- **Zariadenie sa po čase stratí:** zmenilo adresu. Nastavte mu v smerovači pevnú adresu.
- **Po aktualizácii programu z eWeLink zariadenie neodpovedá miestne:** výrobca mohol zmeniť spôsob spojenia. Pozrite návod
  Sonoff LAN.

## Ako to odpojiť a vymazať
Vyberte zariadenia z profilu, spustite `bin/domov sprav 09-moduly`, integráciu v Home Assistante zmažte a cez HACS ju
odinštalujte. Zariadenia a údaje zmažete v aplikácii eWeLink.

## Súkromie a čo odchádza von
V cloudovom režime idú stav a povely cez eWeLink podľa jeho podmienok. V miestnom režime a pri Zigbee ostávajú doma, zariadenie na
Wi-Fi však môže s eWeLink komunikovať ďalej. Dom eWeLink nič neposiela.

## Oficiálna dokumentácia
- https://github.com/AlexxIT/SonoffLAN
- https://www.home-assistant.io/integrations/zha/

## Overené
Sonoff LAN a zariadenia Sonoff na Zigbee: zatiaľ neoverené na zariadení.
