# Samokontrola

## Čo to robí
Každých päť minút dom vyskúša, či rozumie povelom a či vie odpovedať: opýta sa Home Assistanta, potichu povie a prepíše
jednu krátku vetu a pozrie bránu modelov. Nahlas nič nezaznie, nič neopustí dom a nič to nestojí.

- **Čo sa zaseklo, reštartuje sám**, najviac dvakrát za deň: miestny hlas, miestny prepis reči a bránu modelov. Nič iné
  nereštartuje. Home Assistant si stráži a reštartuje jeho vlastný Supervisor.
- **Keď to nepomôže, napíše vám to do telefónu** jednou vetou: čo nejde a čo ide ďalej. Druhá správa príde, keď to zasa
  ide. Keď sa to v ten istý deň vráti, dozviete sa to ešte raz a potom má pokoj, kým to deň nevydrží.
- **V noci nepíše**, správa počká do rána. Čo sa dovtedy opravilo, o tom už nepríde nič.
- Kým sa na dome pracuje, robí sa záloha alebo nejde internet, nereštartuje nič.
- Keď nejde samotný Home Assistant, nemá vám kto napísať. Dozviete sa to hneď, ako sa vráti: odkedy dokedy bol dole.
- **Bez internetu vás hlasové jednotky počúvajú ďalej.** Keď reč prepisuje váš účet AI a nedá sa naň dostať, dom do desiatich
  minút prejde na miestny prepis a potom sa vráti. Miestny rozumie o niečo horšie. Prepis, ktorý ste si vybrali vy, nemení.

**Čo je v neporiadku?** Dom odpovie naraz, čo hlásia snímače, dvere a okná, čo nejde na hlase a čo našla nočná kontrola počítača
a strojov. Čo nevie, prizná. „Je všetko v poriadku?“ je tá istá otázka.

**Čo dom dnes robil?** Vymenuje, čo dnes zapol, vypol alebo prestavil sám od seba, kedy a prečo: „Okolo pol ôsmej ráno som zhasla
tri svetlá, lebo dom ostal prázdny.“ Na „prečo si zhasla?“ povie poslednú takú vec. Ráta len to, čo sa naozaj zmenilo, a čo
prepol človek, vypínač alebo hlas, to nie. Presné časy sú na stránke Domov. Pamätá si len dnešok.

Kedy, kde a prečo to bolo, povie len tomu, koho pozná podľa účtu v telefóne a kto smie vidieť, kto je doma. Hosť, dieťa
a každý, kto sa opýta hlasovej jednotky, počuje len „Zhasla som svetlá.“ Z času a miesta by sa dalo zistiť, kedy bol kto preč.

**Koľko stojí AI.** Dom spočíta odhad za dnešok a mesiac podľa druhu práce, bez textu rozhovorov. Uvidíte ho na stránke Domov.
Keď si určíte mesačnú sumu, napíše vám pri osemdesiatich percentách a po jej minutí. Do konca mesiaca potom poskytovateľovi nič
neposiela a rozhovor povie prečo. Povely a automatizácie idú ďalej. Dom hovorí miestnym hlasom a do desiatich minút začne reč
prepisovať sám, dovtedy vám hlasová jednotka nemusí rozumieť.

## Čo povedať
„Čo je v neporiadku?“ „Čo si dnes robila?“ „Prečo si zhasla?“ „Koľko stojí umelá inteligencia?“

„Prestaň strážiť hlas.“ „Stráž si hlas.“ „Skúšaj aj rozhovor.“ „Neskúšaj už rozhovor.“
„Nastav strop na umelú inteligenciu na desať dolárov.“ „Zruš strop na umelú inteligenciu.“

## Čo nastaviť
| Kde | Na začiatku |
|---|---|
| Strážiť, či hlas funguje | zapnuté |
| Skúšať aj rozhovor s AI, raz za hodinu za zlomok centa | vypnuté |
| Najviac za AI mesačne, nula je bez stropu | 0 $ |

- Skúška rozhovoru pošle poskytovateľovi AI slovo „Ahoj.“ a nič o domácnosti. Platí ju váš účet, preto ju zapínate vy. Bez nej
  dom neplatný kľúč alebo minutý kredit spozná až podľa troch nepodarených rozhovorov.
- Suma je v dolároch, lebo v nich účtuje poskytovateľ, a je to odhad podľa cien, ktoré pozná toto vydanie. Presnú ukáže jeho
  účet, strop si nastavte aj tam. Keď cenu modelu dom nepozná, povie to a so stropom ráta s najvyššou, súčet je potom len odhad.
- Suma sa môže prekročiť najviac o jednu rozbehnutú odpoveď.
- Rozhovor sa zastaví o niekoľko centov skôr, keď by sa ďalšia odpoveď už do sumy nemusela zmestiť. Odpoveď, na ktorú sa dom
  nedočkal, zaráta tiež, lebo ju poskytovateľ mohol zaúčtovať.
- S vypnutým strážením hlasu dom na miestny prepis neprejde. Keď reč prepisuje váš účet AI, hlasové jednotky vám po minutí sumy
  prestanú rozumieť, kým si v asistentovi nevyberiete miestny prepis.

## Keď to nejde
- „Miestny hlas nejde ani po reštarte“: v Home Assistante otvorte Nastavenia, Doplnky, Piper a pozrite jeho záznam. Pri
  prepise reči je to doplnok Whisper.
- „Poskytovateľ AI odmieta kľúč“: v konzole stroja `mozog` vložte nový, postup je v kroku `05-ucty`.
- „Účet u poskytovateľa AI nemá kredit alebo sa minul jeho limit“: doplňte kredit alebo zvýšte limit na stránke poskytovateľa.
  Rozhovor sa potom vráti sám.
- „Poskytovateľ AI odmieta otázky domácnosti“: na stránke poskytovateľa pozrite, či je účet aktívny a či smie používať modely AI.
- „Neviem, či hlas funguje“: strážca nebeží. Spustite `bin/domov over 08-hlas`.
- „Denník domu sa nespustil“ alebo „sa mi nepodarilo prečítať“: integrácia je staršia alebo sa nenačítala.
  Spustite `bin/domov sprav 08-hlas`.
- „Mesačnú sumu na umelú inteligenciu teraz neviem ustrážiť“: dom nevie prečítať strop alebo zapísať náklady, preto nič platené
  neposiela. Počkajte päť minút, a keď to neprejde, určte sumu na stránke Domov znova alebo povedzte „zruš strop na umelú
  inteligenciu“.
- „Neviem zistiť, koľko umelá inteligencia tento mesiac stála“: záznam nákladov sa stratil alebo poškodil. Celá suma sa ráta ako
  minutá, rozhovor sa vráti v novom mesiaci alebo keď sumu zvýšite.
- „O ničom takom neviem“: buď to urobil človek, alebo zariadenie poslúchlo až po dlhšom čase a dom ho s povelom nespojil.

## Ako to vypnúť
`bin/domov modul vypni samokontrola` a potom `bin/domov sprav 09-moduly`. Keď hlas prestane fungovať, zistíte to sami. Mesačná
suma na AI tým prestane platiť, strop si nechajte v účte u poskytovateľa.

## Čo dokladá posledný beh

Miestny príkaz `kardea_strazca.py stav` číta už uložený výsledok. Nespustí ďalšiu skúšku.
Položka `ok` hovorí, či krok môže pokračovať. Pole `vysledok` rozlišuje úspešnú miestnu
kontrolu povelov, hlasu a prepisu (`overene`), poruchu (`porucha`), odloženie (`odlozene`),
vypnutie (`vypnute`) a chýbajúci alebo starý doklad (`neoverene`).

Príznak `kontroly_24h` platí po 24 hodinách úspešných miestnych kontrol bez prerušenia.
Medzi dvomi dokončenými kontrolami smie uplynúť najviac desať minút. Rovnaká hranica platí
pre vek posledného výsledku. Po odložení alebo poruche sa čas počíta od ďalšieho úspechu.
Ani celý deň kontrol nedokladá fungovanie vzdialeného poskytovateľa, prácu agentov alebo
dostupnosť medzi dvomi meraniami. Ukladajú sa iba stav a čas, bez nových nahrávok.

## Keď kontrola nedobehne

Strážca uloží začiatok práce ešte pred kontrolou. Kým neskončí, posledný úspech neplatí.
Ak sa práca preruší, ďalšia dokončená kontrola začína novú sériu. Pred pokusom o opravu
sa znova zisťuje údržba. Zachováva sa denný strop aj odstup medzi pokusmi.

Prvý riadok výstupu `stav` rozlišuje aj tieto údaje.

- `ai` vyjadruje výsledok rozhovoru alebo povolenej skúšky. Čerstvá skutočná odpoveď môže
  nahradiť platenú otázku najviac na hodinu. Ak dôkaz chýba, stav je `neoverene`.
  Vypnutá skúška ani odložená otázka nedokazuje opravu účtu.
- `rozpocet` porovnáva miestny súčet s kladným mesačným stropom. Pri dosiahnutom strope
  (`vycerpany`) alebo neocenených použitiach (`neuplny`) platená skúška počká.
  `pod_stropom` opisuje iba zaúčtované náklady. Dostupnú kapacitu poskytovateľa z neho nepoznáme.
  Chýbajúci doklad zostane `neoverene`. Pôvodný súhlas s platenou skúškou a ochrany brány platia naďalej.
- `poruchy` uchováva posledný prípad každej sledovanej služby. Po troch neúspechoch, ktoré
  pretrvajú do konca kontroly, dostane miestne číslo. Ďalšie zistenia tej istej poruchy ho zachovajú.
  Prípad sa označí ako obnovený až po úspechu služby. Ďalšia porucha potom dostane nové číslo.
  `najskor` je časová hranica podľa doterajších pokusov v sekundách od začiatku unixového času.
  Prázdna hodnota neudeľuje súhlas s opravou. Prehľad prácu nikam neposiela.

Pri obnove zo staršej zálohy porovnajte prípad s existujúcou evidenciou správcu. Samotné
miestne číslo nechráni pred opakovaním práce po návrate k staršiemu stavu.
