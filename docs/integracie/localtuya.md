# LocalTuya

## Na čo to je
LocalTuya ovláda zariadenia Tuya priamo v domácej sieti, bez cloudu výrobcu. Povel je rýchlejší a ide aj bez internetu. Je to
doplnková integrácia od komunity, nie súčasť Home Assistanta. Inštaluje sa cez HACS a jej podporu neposkytuje Redimo ani Tuya.

## Čo potrebujete
- Zariadenia Tuya, ktoré už fungujú v aplikácii Smart Life alebo Tuya Smart ([tuya.md](tuya.md)).
- Miestny kľúč každého zariadenia. Raz ho získate z účtu Tuya podľa návodu LocalTuya; potom už internet netreba.
- HACS v Home Assistante.
- Pevnú adresu zariadení v smerovači.

## Postup pre človeka
1. V smerovači nastavte zariadeniam pevnú adresu.
2. Cez HACS nainštalujte LocalTuya a reštartujte Home Assistant.
3. Pridajte integráciu LocalTuya a zariadenia podľa jej návodu. Miestny kľúč vložte len do jej formulára.
4. Zariadenia zaraďte do izieb. Ak ste ich mali aj cez [tuya.md](tuya.md), do profilu dajte len jedno z nich.
5. Spustite `bin/domov sprav 09-moduly`.

**Bezpečnostné hranice:** platí to isté ako pri [tuya.md](tuya.md): relé s ohrevom, bránou, zámkom alebo ventilom patrí do
`citlive.zariadenia` a jeho citlivý povel čaká na potvrdenie človeka. Po aktualizácii LocalTuya si overte, že sa názvy entít
nezmenili; `citlive.zariadenia` ich uvádza podľa názvu entity.

**Odborník:** zapojenie relé do rozvádzača, kotla alebo pohonu brány robí elektrikár s oprávnením.

## Postup pre agenta
- Smie: navrhnúť doplnenie profilu (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- HACS ani LocalTuya neinštaluje, miestny kľúč ani prihlásenie k účtu Tuya nepýta a nečíta.
- Zámky, brány, alarm, uzávery, kotol a ohrev neovláda ([README.md](README.md), Bezpečnosť vo všetkých integráciách).

## Nastavenie v Redimo Domov
Rovnako ako pri [zariadenia.md](zariadenia.md). Miestny kľúč ostáva v nastavení LocalTuya v Home Assistante, do profilu ani do
trezoru domu sa nepíše.

## Ako overíte, že to funguje
Odpojte na chvíľu internet a povedzte „Zapni svetlo v kuchyni.“ Svetlo sa rozsvieti.

## Časté chyby
- **Zariadenie sa po čase stratí:** zmenilo adresu. Nastavte mu v smerovači pevnú adresu.
- **Zariadenie neodpovedá po zmene v aplikácii výrobcu:** po novom spárovaní má nový miestny kľúč. Vložte ho znova.
- **Zariadenie nejde ovládať naraz z aplikácie aj z LocalTuya:** niektoré prijmú len jedno spojenie. Aplikáciu v telefóne zatvorte.

## Ako to odpojiť a vymazať
Vyberte zariadenia z profilu, spustite `bin/domov sprav 09-moduly` a integráciu LocalTuya v Home Assistante zmažte. Cez HACS ju
odinštalujte. Zariadenia ostávajú v účte Tuya, kým ich tam nezmažete.

## Súkromie a čo odchádza von
Povely a stav idú len v domácej sieti. Zariadenie samo môže ďalej komunikovať s cloudom Tuya podľa podmienok výrobcu; zabráni tomu
len zákaz internetu pre zariadenie v smerovači. Pri získaní miestneho kľúča sa prihlasujete k účtu Tuya.

## Oficiálna dokumentácia
- https://github.com/xZetsubou/hass-localtuya
- https://github.com/rospogrigio/localtuya

## Overené
LocalTuya so skutočnými zariadeniami: zatiaľ neoverené na zariadení.
