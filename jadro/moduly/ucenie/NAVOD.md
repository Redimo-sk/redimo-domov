# Učenie z viet

## Čo povedať
„Čomu si nerozumela?“ „Čo ťa mám naučiť?“

## Čo to robí
Keď vete nerozumie dom ani AI, zapíše si jej text, kedy a v ktorej izbe zaznela. Zvuk si nezapisuje nikdy. Vetu, ktorá vyzerá ako heslo, kód, číslo karty alebo telefónne číslo, si nezapíše, a keď je doma hosť alebo hovorí v izbe pre hostí, tiež nie. Drží najviac 200 viet a najviac 30 dní. Raz za týždeň, keď ich je aspoň päť, vám v Home Assistante napíše, či ich chcete naučiť, v noci a v tichom režime nie.

## Ako to zapnúť
Prečítajte si otázky cez `bin/domov suhlas`. Ak chcete ukladať nepochopené vety, zvoľte `bin/domov suhlas ucenie ano`
a dokončite krok `bin/domov sprav 09-moduly`. Odovzdanie viet agentovi je samostatná voľba.

## Ako dom naučíte
1. Na stránke Domov, v časti Nastavenia, Učenie z viet, vidíte najnovších 50 viet. Vidia ho len správcovia Home Assistanta.
2. Vyberte vetu a potom, čo znamená: rovnaký povel ako niečo, čo dom vie („Zapnúť: Kávovar“), prezývku zariadenia alebo izby, alebo
   Zahodiť. Pri poveloch ako „pridaj mlieko na nákup“ alebo „o päť minút zazvoň“ platí presne uvedená položka alebo čas.
   Ťuknite na Potvrdiť výber. Zahodenú vetu dom vymaže, pri ostatných pripraví návrh.
3. Dom pripraví návrh vlastného doplnku `naucene`. Skontroluje ho ako každú vetu: nesmie sa biť s vetou, ktorej dom už rozumie, a
   nesmie ovládať zámok, bránu, alarm, kameru, uzáver ani ohrev.
4. Nasadí sa, až keď ho schválite: `bin/domov navrhy`, `bin/domov ukaz 3` a `bin/domov schval 3`. Vrátite ho príkazom
   `bin/domov vrat 3`. Aktualizácia ho nezmení.
5. Po povele dom povie, čo sa naozaj stalo, napríklad „Zapla som: Kávovar.“ alebo „Nepodarilo sa zapnúť: Kávovar.“

Každý správca má vlastný výber. Ak sa zoznam medzitým zmenil, ťuknite na Obnoviť zoznam.

## Čo z toho odchádza von
- Nič, kým to nedovolíte.
- Agent domácnosti vety dostane, len keď na otázku `ucenie_agent` odpoviete áno, a to bez izby, času, mien a hesiel. Uvidí ich
  aj poskytovateľ AI, v ktorého účte je agent prihlásený. Naučené vety vidí agent v Gite doplnkov ako každý iný doplnok.
- Z naučeného povelu dom pripraví vzor pre ostatné domy bez mien, izieb a prezývok, napríklad „nalej {spotrebič}“. Do siete
  domácností odíde, len keď ho po schválení návrhu ešte raz schválite vo svojom termináli: `bin/domov siet odide`,
  `bin/domov siet ukaz 3` a `bin/domov siet posli 3`. Kým sieť nebeží, čaká doma.

## Čo treba
- Na učenie aj miesto na návrhy, ktoré pripraví krok `10-agenti`. Agenta pritom spúšťať ani prihlasovať netreba.
- Program `kardea_ucenie.py sluzba` na stroji mozog, ktorý sleduje rozhovory s hlasovou asistentkou.

## Keď to nejde
- **Zoznam je prázdny, hoci dom nerozumel:** skontrolujte, či na stroji mozog beží `kardea_ucenie.py sluzba`.
- **Pri vete chýbajú voľby okrem Zahodiť:** chýba miesto na návrhy, spustite `bin/domov sprav 10-agenti`.

## Ako to vypnúť
`bin/domov modul vypni ucenie` a potom `bin/domov sprav 09-moduly`. Čakajúce vety a vzory sa zmažú. Čo ste už naučili, ostáva v
doplnku `naucene`, ten vypnete príkazom `bin/domov modul vypni doplnok_naucene`.
