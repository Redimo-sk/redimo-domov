# Rozpoznanie a hlas cez Google Cloud

## Na čo to je
Google rozumie slovenským povelom spoľahlivejšie než miestny prepis a hovorí prirodzenejším hlasom. Dom to vie cez váš kľúč
Google v účtoch AI, no len po dvoch samostatných súhlasoch: `prepis_uctom` pre prepis reči a `prirodzeny_hlas` pre hlas. Bez
nich ostáva zvuk aj text doma a hovorí miestny hlas.

## Čo potrebujete
- Kľúč API od Googlu vložený podľa [ucty_ai.md](ucty_ai.md) a hotový krok `05-ucty`.
- Platobné nastavenie a strop výdavkov v účte Google.
- Rozhodnutie o každom súhlase zvlášť.

## Postup pre človeka
1. Vložte kľúč Google podľa [ucty_ai.md](ucty_ai.md).
2. Prepis reči cez Google: `bin/domov suhlas prepis_uctom ano`, potom `bin/domov sprav 08-hlas`.
3. Prirodzený hlas: `bin/domov suhlas prirodzeny_hlas ano`, potom `bin/domov sprav 09-moduly` a hlas si vyberte podľa
   [modulu Hlas](../../jadro/moduly/hlas/NAVOD.md).

## Postup pre agenta
- Smie: `bin/domov sprav 05-ucty`, `bin/domov sprav 08-hlas`, `bin/domov sprav 09-moduly` a `bin/domov over 08-hlas`.
- O súhlasy `prepis_uctom` a `prirodzeny_hlas` sa len opýta, sám ich nezapne. Kľúč nepýta, nečíta ani nevypisuje.
- Integráciu Google Cloud v Home Assistante nepridáva a asistentke prepis ani hlas ručne nemení.

## Nastavenie v Redimo Domov
Kľúč je v trezore na stroji `mozog`, súhlasy v profile domácnosti, pole `suhlasy`. Iné nastavenie netreba.

Home Assistant má aj vlastnú integráciu Google Cloud s kľúčom služobného účtu. Dom ju neodporúča: keď ju domácnosť sama vyberie
pri asistentke, dom túto voľbu nechá tak a jeho súhlasy ju nevypnú. Zvuk povelov potom ide Googlu bez ohľadu na súhlas
`prepis_uctom`.

## Ako overíte, že to funguje
`bin/domov over 08-hlas` povie, či prepisuje účet domácnosti. Povedzte povel a asistentka odpovie hlasom, ktorý ste vybrali.

## Časté chyby
- **Stále prepisuje dom:** chýba súhlas `prepis_uctom` alebo po ňom neprebehol `bin/domov sprav 08-hlas`.
- **Hovorí miestny hlas:** chýba súhlas `prirodzeny_hlas`, nie je vybraný iný hlas, alebo Google neodpovedal do dvoch sekúnd.
  Nebezpečenstvo hlási vždy miestny hlas.
- **Účet prestal odpovedať:** minul sa kredit alebo strop u Googlu ([ucty_ai.md](ucty_ai.md)).

## Ako to odpojiť a vymazať
`bin/domov suhlas prepis_uctom nie` a `bin/domov suhlas prirodzeny_hlas nie`, potom `bin/domov sprav 08-hlas` a
`bin/domov sprav 09-moduly`. Kľúč odoberiete podľa [ucty_ai.md](ucty_ai.md). O vymazanie už odoslaných nahrávok a textov požiadajte
Google.

## Súkromie a čo odchádza von
So súhlasom `prepis_uctom` dostane Google zvuk každého povelu. So súhlasom `prirodzeny_hlas` dostane text každej odpovede a
hlásenia. Z bezplatnej úrovne ich Google podľa svojich podmienok používa na zlepšovanie služieb. Všetko vymenúva
[UDAJE.md](../UDAJE.md), časť Čo dostane účet AI.

## Oficiálna dokumentácia
- https://ai.google.dev/gemini-api/docs
- https://cloud.google.com/speech-to-text/docs
- https://www.home-assistant.io/integrations/google_cloud/

## Overené
Dom bez súhlasu `prepis_uctom` prepisuje sám a bez súhlasu `prirodzeny_hlas` nepošle hlasu ani slovo (testy). Prepis a hlas so
skutočným kľúčom Google: zatiaľ neoverené na zariadení.
