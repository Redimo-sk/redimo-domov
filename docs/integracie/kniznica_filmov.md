# Domáca knižnica filmov

## Na čo to je
Dom navrhne film alebo diel seriálu zo spoločnej knižnice, ktorú máte v Home Assistante, a na požiadanie ho pustí na hlavnom
televízore.

## Čo potrebujete
- Knižnicu filmov pripojenú v Home Assistante, ktorá v prehliadači médií ukazuje filmy a diely.
- Televízor v Home Assistante, ktorý vie tieto filmy prehrať, a zapnutý modul `tv`.
- Súhlas `filmy`.

## Postup pre človeka
1. Pripojte knižnicu v Home Assistante podľa jeho pokynov. V prehliadači médií overte, že filmy vidíte a dajú sa pustiť na hlavnom
   televízore. Vyberte knižnicu bez súkromných videí.
2. Do profilu zapíšte `filmy.kniznica` (časť Nastavenie v Redimo Domov).
3. Potvrďte `bin/domov suhlas filmy ano`.

## Postup pre agenta
- Smie: navrhnúť roly do profilu, `bin/domov sprav 09-moduly`.
- Knižnicu nepripája a o súhlasy `filmy`, `filmy_historia` a `filmy_ai` sa len opýta.

## Nastavenie v Redimo Domov
V profile `filmy.kniznica` a prvý televízor v `tv.televizory`. Voliteľné roly `filmy.udaje`, `filmy.historia` a `filmy.vyber` a
súbor `moduly/filmy.json` opisuje [modul Filmy](../../jadro/moduly/filmy/NAVOD.md).

## Ako overíte, že to funguje
Povedzte „Čo si dnes pozrieme?“ a potom „Pusti ten prvý“.

## Časté chyby
- **Nič neponúkne:** chýba `filmy.kniznica`, súhlas `filmy`, alebo knižnica neposkytuje filmy a diely.
- **Film sa nepustí:** televízor nevie prehrať rovnaké identifikátory médií ako knižnica.

## Ako to odpojiť a vymazať
`bin/domov suhlas filmy nie`, potom `bin/domov modul vypni filmy` a `bin/domov sprav 09-moduly`. Históriu pozerania zmažte v
pôvodnom prehrávači.

## Súkromie a čo odchádza von
Prihlásenie ostáva v integrácii knižnice. Výber a odmietnutia sú v súkromnom úložisku Home Assistanta. Históriu pozerania dom číta
len po súhlase `filmy_historia`. Na zoradenie tipov pošle AI najviac 40 názvov s rokom, len po súhlase `filmy_ai`.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/media_source/
- https://www.home-assistant.io/integrations/media_player/

## Overené
Modul `filmy` na virtuálnom počítači ani so skutočnou knižnicou: zatiaľ neoverené na zariadení.
