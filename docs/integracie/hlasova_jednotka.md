# Hlasová jednotka v izbe

## Na čo to je
Mikrofón s reproduktorom, na ktorý v izbe hovoríte, napríklad Home Assistant Voice Preview Edition. Počúva na svoje budiace
slovo, povel pošle Home Assistantu a odpoveď povie v tej istej izbe. Nie je povinná: povely sa dajú písať aj hovoriť v aplikácii
Home Assistant.

## Čo potrebujete
- Jednotku, ktorú Home Assistant podporuje, a napájanie.
- Domácu Wi-Fi a aplikáciu Home Assistant na jej pridanie.
- Izbu (oblasť) v Home Assistante, v ktorej bude stáť.

## Postup pre človeka
1. Zapojte jednotku a pridajte ju v Home Assistante podľa jeho pokynov.
2. Zaraďte ju do izby (oblasti), v ktorej stojí.
3. Dajte ju na stôl alebo policu, nie vedľa televízora ani reproduktora, najviac tri až štyri metre od miesta, odkiaľ hovoríte.
4. Doplňte ju do profilu domácnosti (časť Nastavenie v Redimo Domov) a spustite `bin/domov sprav 08-hlas` a
   `bin/domov sprav 09-moduly`.

## Postup pre agenta
- Smie: navrhnúť doplnenie profilu (`bin/domov navrh-profilu`), spustiť `bin/domov sprav 08-hlas` a `bin/domov sprav 09-moduly`
  a povedať človeku budiace slovo, ktoré vypíše kontrola.
- Skúšobný zvuk na jednotke prehrá len so súhlasom človeka ([NAVOD-AGENT.md](../NAVOD-AGENT.md), Po krokoch 08 a 09).
- Musí urobiť človek: pridanie jednotky, potvrdenie návrhu profilu a každý súhlas, ktorý pošle zvuk mimo domu.

## Nastavenie v Redimo Domov
V profile v `miestnosti.json` má izba v poli `satelit` svoju jednotku. Budiace slovo je v `domacnost.json`, časť `asistentka`,
pole `budiace_slovo`; jednotka však počúva na to, ktoré má zapnuté v Home Assistante. Profil meníte podľa
[NAVOD-SAM.md](../NAVOD-SAM.md), časť Zmena profilu neskôr.

## Ako overíte, že to funguje
Povedzte budiace slovo a „Koľko je hodín?“. Jednotka odpovie. Na „Ako sa voláš?“ povie, na čo počúva.

## Časté chyby
- **Nepočuje:** skontrolujte prúd a prepínač mikrofónu, povedzte slovo, ktoré má zapnuté, skúste to zblízka, odpojte ju na
  chvíľu od napájania ([NAVOD-CLOVEK.md](../NAVOD-CLOVEK.md), Hlasová jednotka v izbe).
- **Počúva na iné slovo, než je v profile:** nie je to chyba, platí nastavenie na jednotke.
- **Pred každou odpoveďou ju treba osloviť znova:** počúvanie bez oslovenia je vypnuté, kým nedáte súhlas `pocuvanie_po_odpovedi`.

## Ako to odpojiť a vymazať
Vyberte jednotku z profilu (pole `satelit`), spustite `bin/domov sprav 09-moduly` a v Home Assistante zmažte jej zariadenie.
Potom ju vypojte.

## Súkromie a čo odchádza von
Jednotka počúva len na budiace slovo. Zvuk povelu ide na stroj `ha`, prepisuje ho dom a ostáva doma. Poskytovateľ AI ho dostane,
len keď povolíte `bin/domov suhlas prepis_uctom ano`. Vypnete to rovnako so slovom `nie`. Súhlasy `pocuvanie_po_odpovedi` a
`mlcanie` sú na začiatku vypnuté ([UDAJE.md](../UDAJE.md)).

## Oficiálna dokumentácia
- https://www.home-assistant.io/voice-pe/
- https://www.home-assistant.io/voice_control/

## Overené
Hlas s vymyslenými zariadeniami prešiel v Home Assistante. Pridanie skutočnej jednotky, jej aktualizácia a citlivosť mikrofónu:
zatiaľ neoverené na zariadení.
