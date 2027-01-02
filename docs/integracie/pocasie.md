# Predpoveď počasia a prach vonku

## Na čo to je
Dom využíva predpoveď počasia, ktorú už máte v Home Assistante, na výstrahy pred vetrom, mrazom a poľadovicou, na počasie v
rannom prehľade a na pripomienku vetrania. Novú službu sám nepripája. Náhradný údaj o prachu vonku z už pripojenej služby
použije až po súhlase.

## Čo potrebujete
- Integráciu počasia v Home Assistante s predpoveďou pre váš dom.
- Voliteľne vonkajšiu stanicu so snímačmi teploty, dažďa a vetra.
- Pre prach vonku miestny snímač PM2,5, alebo už pripojenú internetovú službu a súhlas `ovzdusie`.

## Postup pre človeka
1. V Home Assistante si pridajte integráciu počasia podľa jeho pokynov, ak ju ešte nemáte.
2. Predpoveď zapíšte do profilu ako rolu `pocasie.domov` (časť Nastavenie v Redimo Domov).
3. Zapnite modul `bin/domov modul zapni pocasie` a spustite `bin/domov sprav 09-moduly`.
4. Prach z internetu: rola `vzduch.prach_internet` a `bin/domov suhlas ovzdusie ano`.

## Postup pre agenta
- Smie: navrhnúť roly do profilu, `bin/domov modul zapni pocasie`, `bin/domov sprav 09-moduly`.
- Integráciu počasia nepridáva a o súhlas `ovzdusie` sa len opýta. Odpoveď zapíše až po áno alebo nie človeka.

## Nastavenie v Redimo Domov
V `roly.json`: `pocasie.domov`, voliteľne `pocasie.teplota`, `pocasie.dazd`, `pocasie.zrazky`, `pocasie.vietor`,
`pocasie.naraz`, `vzduch.prach_vonku` a `vzduch.prach_internet`. Hranice výstrah sú v `moduly/pocasie.json`
([modul Počasie](../../jadro/moduly/pocasie/NAVOD.md), [modul Vzduch](../../jadro/moduly/vzduch/NAVOD.md)).

## Ako overíte, že to funguje
Povedzte „Dobré ráno.“, v prehľade má byť počasie. So stanicou sa opýtajte „Mrzlo v noci?“.

## Časté chyby
- **V rannom prehľade chýba počasie:** v profile nie je `pocasie.domov`, alebo integrácia počasia nefunguje.
- **Predpoveď neuvádza nárazy vetra:** dom to oznámi. Pomôže stanica so snímačom `pocasie.naraz`.
- **Meranie staršie ako pol hodiny** sa nepoužije.

## Ako to odpojiť a vymazať
`bin/domov modul vypni pocasie` a `bin/domov sprav 09-moduly`. Prach z internetu vypne `bin/domov suhlas ovzdusie nie`. Integráciu
počasia zmažete v Home Assistante.

## Súkromie a čo odchádza von
Redimo Domov sám nič neposiela. Služba počasia alebo prachu dostane to, čo jej posiela jej integrácia v Home Assistante,
zvyčajne polohu domu, a vidí internetovú adresu domácnosti. O vymazanie polohy požiadajte poskytovateľa.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/weather/
- https://www.home-assistant.io/integrations/#weather

## Overené
Modul `pocasie` na virtuálnom počítači ani so skutočnou službou: zatiaľ neoverené na zariadení. Ktorú službu počasia Home
Assistant ponúkne pri inštalácii, tento repozitár neurčuje.
