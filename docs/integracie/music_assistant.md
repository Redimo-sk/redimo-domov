# Music Assistant

## Na čo to je
Music Assistant spojí vašu hudbu zo súborov, rádiá a hudobné služby a púšťa ich na reproduktoroch rôznych značiek. V Home
Assistante vytvorí vlastné prehrávače. Modul `hudba` ich môže použiť ako reproduktory v izbách.

## Čo potrebujete
- Server Music Assistant, najjednoduchšie ako doplnok v Home Assistante, a integráciu Music Assistant.
- Reproduktory, ktoré Music Assistant podporuje, napríklad Google Cast ([google_cast.md](google_cast.md)) alebo DLNA
  ([dlna.md](dlna.md)).
- Pri hudobnej službe jej účet; prihlásenie ostáva v Music Assistante.

## Postup pre človeka
1. Nainštalujte Music Assistant podľa jeho návodu a pridajte integráciu Music Assistant v Home Assistante.
2. V Music Assistante zapnite poskytovateľov reproduktorov a hudby, ktoré chcete.
3. Prehrávače Music Assistanta zaraďte v Home Assistante do izieb.
4. Zapíšte ich do profilu (časť Nastavenie v Redimo Domov) a spustite `bin/domov sprav 09-moduly`.

## Postup pre agenta
- Smie: navrhnúť doplnenie profilu (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- Music Assistant neinštaluje, hudobné služby nepripája a prihlásenie k nim nepýta.
- Skúšobný zvuk prehrá len so súhlasom človeka.

## Nastavenie v Redimo Domov
V `miestnosti.json` pole `reproduktor` a pre celý dom rola `hudba.skupina` ([modul Hudba](../../jadro/moduly/hudba/NAVOD.md)).
Ten istý reproduktor zapíšte len raz: buď prehrávač z Music Assistanta, alebo ten pôvodný, nie oba.

## Ako overíte, že to funguje
Povedzte „Pusti rádio v obývačke“ a „Čo to hrá?“. Potom „Zastav hudbu“.

## Časté chyby
- **Hudba hrá dvakrát alebo hlasitosť skáče:** ten istý reproduktor je v profile raz z Music Assistanta a raz z pôvodnej
  integrácie. Nechajte jeden.
- **Hudobná služba nejde:** prihlásenie v Music Assistante vypršalo alebo nejde internet.

## Ako to odpojiť a vymazať
Prehrávače Music Assistanta vyberte z profilu a spustite `bin/domov sprav 09-moduly`. Potom zmažte integráciu v Home Assistante
a doplnok Music Assistant aj s jeho údajmi.

## Súkromie a čo odchádza von
Dom Music Assistantu posiela len povely na prehrávanie. Pripojené hudobné služby vidia, čo si púšťate, podľa svojich podmienok.
Vaše súbory ostávajú doma.

## Oficiálna dokumentácia
- https://music-assistant.io/
- https://www.home-assistant.io/integrations/music_assistant/

## Overené
Modul Hudba s prehrávačmi Music Assistanta: zatiaľ neoverené na zariadení.
