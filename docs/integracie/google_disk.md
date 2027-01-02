# Google Disk ako záloha Home Assistanta

## Na čo to je
Home Assistant vie svoju vlastnú zálohu ukladať aj na Google Disk. Je to ďalšia kópia nastavení Home Assistanta mimo domu, napríklad
pre prípad požiaru alebo krádeže. **Dennú zálohu domu nenahrádza:** tá zálohuje všetky tri stroje aj s trezorom a pamäťou na
miesto, ktoré vyberiete ([ulozisko_zaloh.md](ulozisko_zaloh.md)). Redimo Domov na Google Disk nič neposiela.

## Čo potrebujete
- Účet Google s voľným miestom na Disku. Hotový krok `12-zalohy`.
- **Kde si vytvoríte prístup:** vlastný projekt v Google Cloud Console (console.cloud.google.com), v ňom zapnuté Google Drive API,
  vyplnená obrazovka súhlasu OAuth a klient OAuth podľa návodu Home Assistanta.
- **Najmenšie oprávnenia:** integrácia žiada len prístup k súborom, ktoré sama vytvorí. Ostatné vaše súbory na Disku nevidí.
  Iný rozsah nepovoľujte.
- **Kľúč zadávate sami:** tajomstvo klienta OAuth vložíte sami do formulára Home Assistanta. Šifrovací kľúč záloh Home Assistanta
  uložte do trezoru domácnosti: v konzole stroja `mozog` `domov-trezor vloz HA_ZALOHA_KLUC`. Keď zanikne celý počítač, zanikne
  aj trezor, preto kľúč odložte aj tam, kde máte papierový obnovovací kód trezora z kroku `03-trezor`.
- **Cena:** Google Drive API nič nestojí. Zálohy zaberajú miesto na Disku. Nad bezplatné miesto účtu Google platíte
  predplatné Google One podľa cenníka Googlu.

## Postup pre človeka
1. V Google Cloud Console si založte projekt, zapnite Google Drive API a vytvorte klienta OAuth podľa oficiálnej dokumentácie
   Home Assistanta nižšie. Aplikáciu na obrazovke súhlasu zverejnite, inak Google prihlásenie po siedmich dňoch zruší.
2. V Home Assistante otvorte Nastavenia, Zariadenia a služby, Pridať integráciu, Google Drive, a prihláste sa svojím účtom.
3. V Home Assistante otvorte Nastavenia, Systém, Zálohy. Zapnite automatické zálohy, ako miesto pridajte Google Drive a nechajte
   zapnuté šifrovanie.
4. Šifrovací kľúč záloh si hneď uložte do trezoru (časť Čo potrebujete).

## Postup pre agenta
- Smie: skontrolovať `bin/domov over 12-zalohy` a človeku povedať, že táto záloha dennú zálohu domu nenahrádza.
- Projekt Google, klienta OAuth, prihlásenie ani šifrovací kľúč nevytvára, nepýta, nečíta ani nevypisuje.
- Šifrovanie zálohy na Disku nevypína.

## Nastavenie v Redimo Domov
V Redimo Domov sa nič nenastavuje. Krok `12-zalohy` a jeho kontrola sa tejto zálohy netýkajú a nepočítajú ju.

## Ako overíte, že to funguje
V Home Assistante, Nastavenia, Systém, Zálohy, je pri poslednej zálohe miesto Google Drive. Na Google Disku je priečinok Home
Assistanta so súborom zálohy.

## Časté chyby
- **Po týždni sa záloha prestala nahrávať:** aplikácia na obrazovke súhlasu ostala v testovacom režime. Zverejnite ju a prihláste
  sa znova.
- **Na Disku došlo miesto:** v Home Assistante znížte počet uchovávaných záloh.
- **Záloha sa nedá obnoviť:** chýba šifrovací kľúč. Bez neho ju neotvorí nikto, ani Redimo.

## Ako to odpojiť a vymazať
V Home Assistante odoberte Google Drive z miest záloh a zmažte integráciu. Zálohy na Disku zmažte v priečinku Home Assistanta.
- **Odvolanie prístupu:** na stránke myaccount.google.com, Zabezpečenie, Aplikácie tretích strán s prístupom k účtu, odoberte
  prístup svojho projektu. V Google Cloud Console zmažte klienta OAuth alebo celý projekt.

## Súkromie a čo odchádza von
Na Google Disk odchádza zašifrovaná záloha Home Assistanta: nastavenia, zariadenia, automatizácie, história a prihlásenia
integrácií. Bez šifrovacieho kľúča ju Google neprečíta. Google vidí veľkosť, čas a internetovú adresu domácnosti. Trezor domácnosti
zo stroja `mozog` v nej nie je. Súhlas v Redimo Domov netreba, zálohu pripája len človek v Home Assistante.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/google_drive/
- https://www.home-assistant.io/common-tasks/general/#backups

## Overené
Záloha Home Assistanta na Google Disk a jej obnova: zatiaľ neoverené na zariadení.
