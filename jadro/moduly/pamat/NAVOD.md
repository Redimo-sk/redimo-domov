# Pamäť a pripomienky

## Čo povedať
„Zapamätaj si, že náhradné kľúče sú u susedov.“ „Kde sú náhradné kľúče?“ „Čo vieš o kotle?“ „Zabudni na kľúče.“
„Pripomeň mi zajtra o desiatej zavolať lekárovi.“ „Aké mám pripomienky?“ „Zruš pripomienku o lekárovi.“

Čo sa opakuje: „Každý týždeň mi pripomeň poliať kvety.“ „Vývoz plastu je každý druhý týždeň v stredu.“ „Mama má narodeniny
piateho mája.“ „Narodeniny pripomeň týždeň vopred.“ „Kedy je vývoz plastu?“ „Vynechaj vývoz plastu.“

## Čo to robí
- **Zapamätá si** len to, o čo ju výslovne požiadate. Funguje bez internetu aj bez účtu AI.
- Keď poviete, že tá istá vec je inde, platí novšie miesto. Povie vám, čo mala zapamätané predtým.
- Čo nevie, prizná. Keď má zapamätané len niečo podobné, povie to.
- **Zabudne** až vtedy, keď vám povie, čo zmaže, a vy do dvoch minút odpoviete „áno“. „Nie“ to zruší.
- **Heslá, prístupové kódy, PIN, čísla kariet a rodné čísla odmietne.** Počul by ich každý, kto sa opýta. Radšej
  odmietne aj neškodnú vetu, napríklad kde je papier s heslom.
- **Pripomienku** v určený čas povie v dome a pošle do telefónu. V noci ju hneď napíše a povie ráno, v tichom režime ju len
  napíše.
- Keď nikto nie je doma, napíše ju hneď a povie po návrate.
- Po výpadku prúdu alebo reštarte dopovie, čo zmeškala najviac o dve hodiny. Staršie len napíše, z opakovaných len poslednú.
- **Domáci termín** je opakovaná vec bez hodiny. Odpad pripomenie večer vopred, ostatné v ten deň ráno, v rannom prehľade alebo
  o deviatej. Keď chcete skôr, povedzte „týždeň vopred“. V noci nehovorí ani nepíše, zmeškané povie ráno.
- **Sezónne práce**, napríklad zimné pneumatiky alebo komín, si vyberiete na stránke Domov v nastaveniach alebo hlasom: „Aké
  sezónne práce vieš pripomínať?“ „Pripomínaj zimné pneumatiky.“ Sama žiadnu nezapne.

## Dobré vedieť
- Odpoveď vždy povie celý deň aj čas, preto ju počúvnite. „Zajtra o tretej“ je popoludní, „zajtra o ôsmej“ ráno. „Zajtra“ bez
  hodiny znamená o deviatej.
- „O hodinu vypni rúru“ je pripomienka pre vás, rúru dom sám nevypne. „O hodinu zhasni svetlo“ urobí dom sám.
- Opakovať vie každý deň, pracovný deň (bez sviatkov), týždeň, druhý, tretí a štvrtý týždeň, mesiac, dva, tri a šesť mesiacov
  a rok. Keď deň v mesiaci nie je, platí jeho posledný deň.
- „Vynechaj“ preskočí len najbližší termín. „Zruš pripomienku“ sa pri opakovanej najprv opýta a zruší ju celú.
- Pripomienky vidíte aj v aplikácii Home Assistant v zozname úloh **Pripomienky domu**. Môžete ich tam pridať, upraviť aj
  odškrtnúť. Odškrtnuté v noci zmiznú, opakovaná sa posunie na ďalší termín. Celú ju zrušíte zmazaním.
- Prvá veta poznámky, napríklad „Opakuje sa každý druhý týždeň od 14. 1. 2026.“, hovorí domu, ako sa vec opakuje. Čo dopíšete za
  ňu, ostane.

## Čo nastaviť
| Kde | Na začiatku |
|---|---|
| Domáce termíny pripomenúť večer vopred o | 18:00 |
| Sezónne práce, každá zvlášť | vypnuté |

## Čo o mne dom vie
- Veta, ktorú poviete alebo napíšete zo svojho telefónu prepojeného s platným členstvom, je vaša. Vety z hlasovej jednotky a vety spred zavedenia osobnej pamäte sú spoločné.
- V aplikácii Home Assistant otvorte Nastavenia, Zariadenia a služby, Redimo Domov, Nastaviť a **Čo o mne dom vie**. Uvidíte svoje
  vety, každú opravíte alebo zmažete, aj všetky naraz. Kto smie ovládať celý dom, vidí a mení tam aj spoločné vety. Vety iného
  člena tam nevidí nikto.
- Dieťa svoje vety len vidí. Samotná rola dospelého ani správcu nedáva prístup k vetám dieťaťa. Prístup opatrovníka tu zatiaľ nie je dostupný.
- „Čo si o mne pamätáš?“ v telefóne ich vymenuje. Hlasová jednotka nevie, kto hovorí, preto len povie, kde ich nájdete.

## Hľadanie podľa významu
- Keď dovolíte `pamat_vyznam` a váš účet AI má model na pamäť, nájde „kde je rezervný kľúč“ aj vetu „náhradné kľúče sú u
  susedov“. Pamäť sa spočíta postupne, najviac 200 viet denne, preto to pri veľkej pamäti chvíľu trvá.
- Bez súhlasu, bez účtu a bez internetu hľadá podľa slov ako doteraz. Výpadok odpoveď nezdrží o viac než sekundu.
- Čo pri tom odíde k poskytovateľovi AI, je v [docs/UDAJE.md](../../../docs/UDAJE.md). Vypnete to `bin/domov suhlas pamat_vyznam nie`.

## Kto to vidí
- Pamäť je len vo vašej databáze doma a zálohuje sa s ňou. Neposiela sa ani Redimu. So súhlasom `pamat_vyznam` odíde text viet a
  otázok na výpočet k poskytovateľovi vášho účtu AI.
- **Pri povolenom hľadaní podľa významu môže každých 15 minút odísť k poskytovateľovi aj text viet na pozadí, bez otázky.** Keď ste povolili súhrn dňa pre rozhovor
  a pýtate sa zo svojho telefónu, dostane AI najviac päť viet, ktoré majú s otázkou spoločné slovo. Jednoduché otázky zodpovie dom
  sám, bez AI. Čo zapamätané nemá, s tým sa obráti na rozhovor, ak ho máte zapnutý.
- Opýtať sa môže každý, kto je v dome, aj návšteva.
- **Pripomienky sú spoločné pre celú domácnosť**, dom to pri prvej aj povie. Hlasová jednotka nevie, kto hovorí, preto ich prečíta
  každému, kto je doma. Zo svojho telefónu ich vypočuje a zmení len člen, ktorému správca dovolil ovládať celý dom, hosť ani
  dieťa nie. Čo má ostať len vaše, si zapíšte do vlastného telefónu.
- Home Assistant si povely drží vo svojej histórii, zvyčajne desať dní, a v nich aj vaše vety.
- Keď máte domácu skupinu, vidia spoločné vety aj vaše ostatné domy. Vypne to `bin/domov skupina vypni pamat`.

## Pri odchode a návrate

Prihlásený účet bez väzby na člena môže čítať spoločné vety. Na ukladanie z telefónu ho najprv prepojte s členom.
Dočasne neplatný alebo zrušený člen túto náhradnú cestu nemá. Svoje vety môžete vymazať ešte pred odchodom.
Zrušením členstva sa k nim stratí prístup, zostanú však v oddelenej tabuľke až do výmazu.
Správca počítača ich vie zmazať podľa čísla. Do skupiny domov sa neposielajú.
Ak vrátite len programy, staršia verzia osobné vety neuvidí. Nové vety v nej sú spoločné.
Pred ďalším ukladaním osobných viet obnovte verziu s podporou osobnej pamäte aj v Home Assistante.

## Všetko vypísať, opraviť a zmazať
Na počítači s Proxmoxom v priečinku `/opt/redimo-domov`: `bin/domov pamat` všetko vypíše s číslami, `bin/domov pamat oprav 12`
zmení vetu číslo 12, `bin/domov pamat zmaz 12` ju zmaže a `bin/domov pamat zmaz vsetko` zmaže všetko. Spúšťa to človek, nie
agent, lebo výpis agenta by odišiel do jeho účtu AI.

## Keď to nejde
- **„Pamäť sa mi teraz neozýva“:** povedzte to svojmu agentovi, spustí `bin/domov over 07-pamat` a `bin/domov sprav 07-pamat`
  a potom `bin/domov sprav 09-moduly`. Pripomienky fungujú aj vtedy.
- **Pripomienka nezaznela:** pozrite, či nie je zapnutý tichý režim, a zoznam **Pripomienky domu** v aplikácii.

## Ako to vypnúť
`bin/domov modul vypni pamat`, potom `bin/domov sprav 07-pamat` a `bin/domov sprav 09-moduly`. Čo je zapamätané, ostane
v databáze a zoznam pripomienok v Home Assistante. Späť sa zapne `bin/domov modul zapni pamat` a tými istými dvoma krokmi.
