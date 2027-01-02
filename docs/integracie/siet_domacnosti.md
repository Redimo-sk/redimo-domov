# Sieť domácností

## Na čo to je
Domácnosti sa v sieti delia o skúsenosti a osvedčené riešenia. Vaša v nej vystupuje len pod kódom. **Zatiaľ sa do nej vstupuje len
na pozvánku** a požiadať o ňu sa ešte nedá. Na bežné používanie domu ju nepotrebujete.

## Čo potrebujete
- Pozvánku od Redima a účet Redimo ID z nej.
- Súhlas so sieťou po prečítaní celého textu `bin/domov siet stav`.

## Postup pre človeka
1. Bez pozvánky nerobte nič, krok `14-siet` prejde sám a nič nespustí.
2. S pozvánkou si prečítajte celý text `bin/domov siet stav`: čo odchádza a čo nikdy.
3. Keď súhlasíte, `bin/domov siet suhlasim`. Keď nie, `bin/domov modul vypni siet`.
4. Preukaz: v portáli Redimo ID sa prihláste účtom z pozvánky, portál ukáže výzvu s 22 znakmi, a vo svojom termináli spustite
   `bin/domov siet preukaz <výzva>`. Obnovovací kód siete si odpíšte a žiadosť z obrazovky vložte v portáli.

## Postup pre agenta
- Smie: `bin/domov siet stav`, pripraviť text `bin/domov siet napis`, `bin/domov siet odide`, `bin/domov siet ukaz <číslo>`,
  `bin/domov siet precitaj sprava`.
- Musí urobiť človek: súhlas, `bin/domov siet preukaz <výzva>` a každé `bin/domov siet posli <číslo>` vo svojom termináli.
  `bin/domov siet priame zapnut` a `bin/domov siet dobrovolnicke zapnut` prezradia internetovú adresu domácnosti, zapnúť ich smie
  agent len na výslovnú žiadosť človeka.

## Nastavenie v Redimo Domov
V profile modul `siet`. Podrobnosti v [SIET.md](../SIET.md) a [NAVOD-CLOVEK.md](../NAVOD-CLOVEK.md), časť Sieť domácností.

## Ako overíte, že to funguje
`bin/domov siet stav` ukáže, čo odchádza, a stav siete. Pri novom uzle `bin/domov siet uzol --json`.

## Časté chyby
- **Krok čaká na preukaz:** nezakladajte druhú žiadosť ani domácu skupinu, preukaz si dom stiahne sám do desiatich minút.
- **Prepojovací server vypadol:** schválené texty počkajú u vás.

## Ako to odpojiť a vymazať
`bin/domov modul vypni siet`, kedykoľvek a hneď. Zastaví sa tým aj domáca skupina, ostatné v dome ide ďalej. Čo ste do siete poslali,
majú všetky domácnosti aj Redimo a späť sa to spoľahlivo vziať nedá.

## Súkromie a čo odchádza von
Texty odídu, len keď schválite presné znenie. Samo odchádza len kód domu s preukazom a potvrdenie, čo už má od ostatných. Dom nikdy
nepošle mená, adresu, telefón, e-mail, polohu, zvuk, obraz, rozhovory, kto je doma, stavy a názvy zariadení, heslá a kľúče.
Internetovú adresu vidia servery, cez ktoré sa dom pripája. U vás ležia kópie správ iných domov, najviac 2 GB miesta a 200 MB
prenosu denne.

## Oficiálna dokumentácia
- [SIET.md](../SIET.md)
- [SAMOSTATNY-UZOL.md](../SAMOSTATNY-UZOL.md)

## Overené
Dva skúšobné domy si v sieti vymenili správy 25. 12. 2026 ([README.md](../../README.md)). Vstup s pozvánkou vo vašom dome: zatiaľ
neoverené na zariadení.
