# Samokontrola

## Čo to robí
Každých päť minút dom preverí Home Assistant, hlas, prepis krátkej vety a bránu modelov. Skúška je tichá, miestna a bezplatná.

- **Najviac dvakrát denne** reštartuje iba zaseknutý miestny hlas, prepis či bránu modelov. Home Assistant reštartuje jeho Supervisor.
- Ak oprava nepomôže, do telefónu dostanete správu, čo nejde a čo funguje. Druhá potvrdí nápravu.
  Ak sa porucha vráti v ten istý deň, dom ju ohlási ešte raz. Potom čaká na celý deň bez poruchy.
- V noci správy počkajú do rána. O dovtedy vyriešených poruchách už nepíše.
- Počas údržby, zálohovania a výpadku internetu dom nič nereštartuje.
- Začiatok a koniec výpadku Home Assistanta sa dozviete hneď po jeho návrate.
- **Bez internetu funguje aj hlas.** Ak vypadne prepis cez AI, do desiatich minút ho zastúpi menej presný miestny prepis.
  Po obnove sa vráti pôvodný. Váš vlastný výber prepisu dom nemení.

**Čo je v neporiadku?** Dom odpovie naraz, čo hlásia snímače, dvere a okná, čo práve trápi počítač (plný alebo horúci disk, pamäť, stojaci stroj, zmenená adresa), čo nejde na hlase a čo našla nočná kontrola počítača a strojov. Čo nevie, prizná, aj keď sa
stráž počítača dlho neozvala. „Je všetko v poriadku?“ je tá istá otázka. Počítač sa stráži aj bez tohto modulu, správa o ňom príde do upozornení v Home Assistante, rovnako ako z nočnej kontroly.

**Čo dom dnes robil?** Vymenuje iba dnešné skutočné zmeny, ktoré vykonal sám. Vynechá zásahy človeka, vypínača a hlasové povely.
Na „Prečo si zhasla?“ vysvetlí posledný taký zásah. Presné časy nájdete na stránke Domov.
Kedy, kde a prečo niečo urobil, povie iba cez účet v telefóne s právom vidieť prítomnosť. Hosť, dieťa a každý pri hlasovej jednotke počuje len „Zhasla som svetlá.“ Podrobnosti by prezradili neprítomnosť.

**Koľko stojí AI?** Na stránke Domov nájdete odhad za deň a mesiac podľa druhu práce, bez textov rozhovorov.
Pri 80 % mesačnej sumy a po jej minutí dom napíše. Potom do konca mesiaca nič neposiela poskytovateľovi a v rozhovore vysvetlí prečo.
Povely a automatizácie fungujú ďalej. Hlas je miestny, prepis sa prepne do desiatich minút. Dovtedy vám jednotka nemusí rozumieť.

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

- Skúška rozhovoru pošle poskytovateľovi AI slovo „Ahoj.“ a nič o domácnosti. Platí ju váš účet, preto ju zapínate vy. Bez nej dom neplatný kľúč alebo minutý kredit spozná až podľa troch nepodarených rozhovorov.
- Suma je v dolároch, lebo v nich účtuje poskytovateľ, a je to odhad podľa cien, ktoré pozná toto vydanie. Presnú ukáže jeho účet, strop si nastavte aj tam. Keď cenu modelu dom nepozná, povie to a so stropom ráta s najvyššou,
  súčet je potom len odhad.
- Suma sa môže prekročiť najviac o jednu rozbehnutú odpoveď.
- Rozhovor sa zastaví o niekoľko centov skôr, keď by sa ďalšia odpoveď už do sumy nemusela zmestiť. Odpoveď, na ktorú sa dom nedočkal, zaráta tiež, lebo ju poskytovateľ mohol zaúčtovať.
- S vypnutým strážením hlasu dom na miestny prepis neprejde. Keď reč prepisuje váš účet AI, hlasové jednotky vám po minutí sumy prestanú rozumieť, kým si v asistentovi nevyberiete miestny prepis.

## Keď to nejde
- „Miestny hlas nejde ani po reštarte“: v Home Assistante otvorte Nastavenia, Doplnky, Piper a pozrite jeho záznam. Pri prepise reči je to doplnok Whisper.
- „Poskytovateľ AI odmieta kľúč“: v konzole stroja `mozog` vložte nový, postup je v kroku `05-ucty`.
- „Účet u poskytovateľa AI nemá kredit alebo sa minul jeho limit“: doplňte kredit alebo zvýšte limit na stránke poskytovateľa. Rozhovor sa potom vráti sám.
- „Poskytovateľ AI odmieta otázky domácnosti“: na stránke poskytovateľa pozrite, či je účet aktívny a či smie používať modely AI.
- „Neviem, či hlas funguje“: strážca nebeží. Spustite `bin/domov over 08-hlas`.
- „Denník domu sa nespustil“ alebo „sa mi nepodarilo prečítať“: integrácia je staršia alebo sa nenačítala. Spustite `bin/domov sprav 08-hlas`.
- „Mesačnú sumu na umelú inteligenciu teraz neviem ustrážiť“: dom nevie prečítať strop alebo zapísať náklady, preto nič platené neposiela. Počkajte päť minút, a keď to neprejde, určte sumu na stránke Domov znova alebo povedzte
  „zruš strop na umelú inteligenciu“.
- „Neviem zistiť, koľko umelá inteligencia tento mesiac stála“: záznam nákladov sa stratil alebo poškodil. Celá suma sa ráta ako minutá, rozhovor sa vráti v novom mesiaci alebo keď sumu zvýšite.
- „O ničom takom neviem“: buď to urobil človek, alebo zariadenie poslúchlo až po dlhšom čase a dom ho s povelom nespojil.

## Ako to vypnúť
`bin/domov modul vypni samokontrola` a potom `bin/domov sprav 09-moduly`. Keď hlas prestane fungovať, zistíte to sami. Mesačná suma na AI tým prestane platiť, strop si nechajte v účte u poskytovateľa.

## Čo dokladá posledný beh
Príkaz `kardea_strazca.py stav` číta uložený výsledok bez novej skúšky. Podľa `ok` môže krok pokračovať.
Pole `vysledok` rozlišuje úspech miestnej kontroly povelov, hlasu a prepisu (`overene`), poruchu (`porucha`),
odloženie (`odlozene`), vypnutie (`vypnute`) a chýbajúci či starý doklad (`neoverene`).

Pre `kontroly_24h` treba 24 hodín úspešných miestnych kontrol. Odstup medzi dokončenými kontrolami aj vek poslednej smú byť najviac desať minút.
Po odložení či poruche sa čas ráta od ďalšieho úspechu. Výsledok nič nehovorí o poskytovateľovi, práci agentov ani čase medzi meraniami.
Ukladá sa iba stav a čas, bez nových nahrávok.
Strážca vopred uloží začiatok kontroly. Dovtedy platný úspech prestane platiť. Po prerušení ďalšia dokončená kontrola začne novú sériu.
Pred opravou znova preverí údržbu a dodrží denný strop aj odstup medzi pokusmi.

Prvý riadok výstupu `stav` uvádza aj tieto údaje.
- `ai` ukazuje výsledok rozhovoru alebo povolenej skúšky. Skutočná odpoveď nahradí platenú otázku najviac na hodinu.
  Bez dokladu platí `neoverene`. Vypnutá ani odložená skúška nepotvrdzuje opravu účtu.
- `rozpocet` porovnáva miestny súčet s kladným stropom. Pri jeho dosiahnutí (`vycerpany`) či neocenenom použití (`neuplny`) platená skúška počká.
  `pod_stropom` platí len pre zaúčtované náklady. Kapacitu poskytovateľa nepoznáme. Bez dokladu platí `neoverene`. Súhlas aj ochrany brány zostávajú v platnosti.
- `poruchy` uchováva posledný prípad každej služby. Po troch neúspechoch trvajúcich do konca kontroly dostane miestne číslo.
  Až úspech označí službu za obnovenú a ďalšia porucha dostane nové číslo. `najskor` je hranica podľa predošlých pokusov v sekundách od začiatku unixového času.
  Prázdna hodnota nepovoľuje opravu. Prehľad prácu nikam neposiela.

Po obnove zálohy porovnajte prípad s evidenciou správcu. Samotné miestne číslo nezabráni opakovaniu práce.
