# Sieť domácností

Návrh 0.21 z 24. 12. 2026. Hotový je základ (denník, preukaz, podpisovač, sklad), pravidlá hodnotenia, rady a uzávierky, listiny
členov, výmena zápisov medzi uzlami, ich spojenie a program domácej skupiny. Spojenie je overené na skutočnej knižnici medzi dvoma oddelenými
sieťami vrátane výpadku relé (`skusky/siet_spojenie.py`). Sieť ešte nebeží: vydanie nemá údaje centrály. Domácu skupinu nasadí krok `14-siet`, na skutočnom počítači ešte neoverený, a chýba potvrdenie listín v telefóne. Tento popis je záväzný pre
každého, kto na sieti pracuje. Presné polia sú v kapitole Presné tvary.
Súkromnú linku domácnosti s podporou opisuje [KANAL.md](KANAL.md), tá ostáva a sieť ju nenahrádza. Ľudí, ich úlohy a práva vo viacerých
domácnostiach opisuje [CLENOVIA.md](CLENOVIA.md).

## Dve rôzne veci
Domácnosti jedného používateľa si vymieňajú všetko. S cudzími spolupracujú rovnako naplno, ale anonymne.

| | Domáca skupina | Sieť Redimo Domov |
|---|---|---|
| Kto | domácnosti jedného používateľa | všetky uzly vrátane cudzích a firemných |
| Čo sa vymieňa | predvolene všetko okrem hesiel a kľúčov | len technické veci, nič o ľuďoch a ich dome |
| Kto to vidí | domy skupiny, človek podľa svojho členstva | všetci, navonok len kód uzla |
| Súhlas | jeden, pri spojení domov | jeden, pri inštalácii |
| Cesta | priamo medzi domami, zašifrované kľúčom skupiny | podpísaný denník siete |

Skupinu opisuje kapitola Domáca skupina, všetko ostatné v tomto popise je o sieti.

## Čo má sieť dokázať
1. Každá domácnosť môže ostatným ponúknuť skúsenosť, odporúčanie alebo celé riešenie. Čo sa osvedčí, dostanú vo
   vydaní všetci a každý si to zapne dobrovoľne.
2. Kto sieti prispieva spoľahlivo a užitočne a je v nej dlhšie, získava vyššie hodnotenie, a tým väčšiu váhu.
3. Keď vypadne ktorýkoľvek uzol vrátane centrály, nič sa nestratí a ostatní pracujú ďalej.
4. Každá skupina domácností si smie založiť vlastnú vetvu. Spoločná je hlavná vetva: mení ju centrála (Redimo), ktorá má najvyššie
   právo, a keď mlčí, nadpolovičná väčšina rady najlepšie hodnotených uzlov.

**Spolupráca je súčasť produktu a po inštalácii beží.** Agent pri inštalácii na jednej obrazovke povie, čo odchádza a čo nikdy, a správca to
potvrdí spolu s inštaláciou. Vypnúť sa dá kedykoľvek jedným tlačidlom: domácnosť potom funguje sama, len bez hlasu a hodnotenia. Všetko
v dome funguje aj bez siete a bez internetu. Na začiatok je sieť len pre domácnosti v EÚ a EHP.

## Slová
| Slovo | Význam |
|---|---|
| uzol | jeden počítač s Redimo Domov, navonok len kód `uzol-…` a prezývka, ak si ju zvolí; môže na ňom byť viac domácností |
| domácnosť | ľudia, izby a zariadenia pod jedným stálym číslom; vie sa presťahovať na iný uzol ([CLENOVIA.md](CLENOVIA.md)). Kde sa ďalej hovorí o domácnosti v sieti, koná za ňu jej uzol: má jeden denník, jedno hodnotenie a najviac jeden hlas |
| správca, majiteľ | človek s úlohou `vlastnik` v domácnosti; za uzol rozhoduje správca domácnosti, ktorá ho prevádzkuje |
| domáca skupina | domácnosti jedného používateľa, ktoré si vymieňajú údaje priamo medzi sebou |
| centrála | uzol Redima pri Redimo ID, hlavná autorita; beží na ňom ten istý program ako inde, navyše má svoj kľúč |
| oporný uzol | spoľahlivý uzol, ktorý so súhlasom majiteľa drží všetky balíky a môže prevádzkovať relé |
| denník | podpísané zápisy jedného uzla, ktoré majú všetci |
| tep | krátka podpísaná správa „žijem“, drží sa len posledná |
| uzávierka | denný podpísaný súhrn s poradovým číslom, od ktorého sa odvíja hodnotenie, rada a platnosť hlasov |
| rada | najviac 33 najlepšie hodnotených spôsobilých uzlov, ktoré sú online a reagujú |
| hlavná vetva | spoločná verzia Redimo Domov, ktorú dostávajú všetci |
| vetva | vlastná verzia skupiny domácností, zapne si ju, kto chce; s domácou skupinou nesúvisí |

## Čo sa zdieľa a čo nikdy
- **Spoločné, vidia všetky uzly:** poznatky, odporúčania, riešenia, hodnotenia, posudky, rozhodnutia, vydania, zoznam uzlov.
- **Len domy domácej skupiny:** čo vymenúva kapitola Domáca skupina.
- **Len domácnosť a Redimo:** otázky podpory a technický stav cez kanál.
- **Nikdy do siete:** rozhovory, zvuk, obraz, mená, adresy, poloha, názvy miestností a zariadení, členovia, zloženie domácej skupiny,
  tajomstvá. Heslá, kľúče a obraz z kamier sa nekopírujú ani v domácej skupine.

**Samo odchádza** len to, čo má pevné polia bez voľného textu: odtlačok poruchy a jej vyriešenie (kód, modul, verzia), výsledok skúšky verzie
alebo riešenia, hodnotenie zo zoznamu, posudok, hlas podľa pravidiel, tep, potvrdenky, preposielanie a uloženie zašifrovaných kúskov.

**Texty a riešenia** pripraví agent sám. Prejdú kontrolou tajomstiev a osobných údajov, rovnakou ako v kanáli, a navyše miestnym slovníkom: mená
ľudí, miestností a zariadení, adresy a siete tejto domácnosti. Potom sú 24 hodín v prehľade **Čo odíde** presne v znení, v akom odídu. Človek ich
tam vie zastaviť alebo poslať hneď, inak odídu samy. Keď si kontrola nie je istá, čakajú na človeka bez lehoty. Kto chce, zapne si
schvaľovanie každého textu. Kontrolu zopakuje každý uzol, ktorý zápis prijme, už bez miestneho slovníka.

Čo má domácnosť za zariadenia a čo používa, sa samo nezverejňuje, len ako súčasť konkrétneho poznatku.

**Práca agenta pre sieť** (posudky, skúšky) ide len z voľnej kapacity predplatného domácnosti, najviac 5 % týždenného limitu. Pri platbe podľa
spotreby je predvolene 0. Správca to vie zmeniť.

Pri každom cudzom obsahu je tlačidlo Nahlásiť. Vybaví ho človek v Redime a odstránenie odôvodní. Keď centrála mlčí, rada smie obsah len
dočasne skryť. Dôvod vymazania, pozastavenia alebo vylúčenia dostane celý len dotknutá domácnosť, ostatní vidia iba druh zo zoznamu.

**Čo príde zo siete, je údaj, nikdy príkaz.** Kód domácnosti zmení len podpísané vydanie alebo doplnok, ktorý schválil správca.
V domácej skupine platia pre spoločné opravy jej vlastné pravidlá.

## Domáca skupina
Domy jedného používateľa vedia o sebe všetko a spolu pracujú na oprave a vývoji. Práva a listiny sú v `jadro/siet/clenstvo.py` (tvary v
[CLENOVIA.md](CLENOVIA.md)), výmena, stráž, zastúpenie, zálohy a povely v `jadro/siet/skupina.py` (tvary v kapitole Domáca skupina presne).
Spoločný vývoj z bodu 10 sa ešte len pripravuje.

1. **Vznik.** Skupinu založí listina správcu. Ďalší dom sa pridá, keď to potvrdí správca oboch domov, môže to byť ten istý človek: najprv dom
   súhlasí vo vlastnej reťazi, potom ho potvrdí správca domu, ktorý je v skupine najdlhšie. Dom je najviac v jednej skupine a odíde z nej
   aj sám, bez súhlasu ostatných. Pred predajom alebo odovzdaním domu iným ľuďom z nej má odísť.
2. **Odchod.** Hneď sa vymení kľúč skupiny a ostatné domy do 30 dní zmažú údaje domu, ktorý odišiel. Spoločné riešenia ostávajú a listiny
   potrebné na overenie tiež. Nový kľúč vyrobí najdlhšie zapojený dom z tých, čo práve žijú, a pošle ho len domom, ktoré v skupine ostali.
   Značka kľúča sa počíta zo zloženia skupiny, preto každý dom vie, že starý kľúč už neplatí. Kľúč sa vymení aj pri vstupe.
3. **Čo sa vymieňa.** Predvolene je zapnuté všetko:

   | Kedy | Položky |
   |---|---|
   | hneď | `stav` domu, `poplachy`, `pritomnost` (kto je doma), `kamery_udalosti` (čo a kedy) |
   | priebežne | `merania`, `spotreba`, `zariadenia` a ich stav, `poruchy` a opravy, `verzie`, `stav_zaloh`, zašifrovaná `zaloha` |
   | pri zmene | `rutiny`, `automatizacie`, `nastavenia`, naučené `vety`, `pamat` domu, `poucenia`, hotové `riesenia` |
   | len do domov človeka | `o_cloveku` (čo o ňom dom vie), `oslovenie`, `kalendar`, `budiky` |
   | nikdy | `hesla`, `kluce`, `obraz` z kamier |

4. **Osobné veci človeka** idú do domov, kde je členom, aby ho poznal každý jeho dom. Do iných domov nejdú a iným ľuďom sa neukážu. Človek
   raz v každom z dvoch domov potvrdí, že aj ten druhý je jeho. Bez toho by si správca mohol cudzieho človeka pridať do svojho domu
   a vypýtať si jeho kalendár.
5. **Obraz z kamier** sa nekopíruje. Pozerá sa priamo v dome, kde kamera je, podľa práv.
6. **Heslá a kľúče nikdy nejdú.** Každý dom má vlastný trezor, preto napadnutý dom neotvorí ostatné.
7. **Vypnutie.** Správca vie ktorúkoľvek položku pre svoj dom vypnúť, platí to pre odosielanie aj príjem. Dospelý vie vypnúť zdieľanie
   svojej prítomnosti.
8. **Vzájomná stráž.** Domy si raz za minútu dajú vedieť, že žijú. Keď jeden mlčí päť minút, ostatné to ohlásia jeho správcom aj s posledným
   známym stavom (poplach, teploty, batérie). Keď sa vráti, dostane všetko, čo zmeškal, s pôvodným časom.
9. **Zastúpenie.** Posledný stav stíchnutého domu vidno z iného domu a jeho oznamy doručí ten, kto môže. Každý dom drží zašifrovanú zálohu
   aspoň dvoch iných, takže nový počítač sa obnoví aj bez centrály. Rozhranie počíta aj s tým, že hlas a rozhovor domu bez vlastného
   stroja `mozog` dočasne obslúži iný dom.
10. **Spoločný vývoj.** Agenti domov skupiny majú spoločný zoznam porúch a úloh, píšu si bez schvaľovania jednotlivých správ a delia si prácu.
    Čo jeden opraví a overí, ostatné si samy stiahnu, zálohujú, vyskúšajú a pri chybe vrátia. Zmenu zámkov, alarmu, ohrievačov a práv ľudí
    potvrdí správca, raz pre celú skupinu.
11. **Povel do iného domu** vykoná vždy cieľový dom podľa členstva človeka. Agent iného domu smie predvolene len opravy a aktualizácie modulov,
    nikdy citlivé povely.
12. **Verejná sieť nevie, ktoré uzly tvoria skupinu.** Mená, členovia ani zloženie skupiny nejdú do denníka siete. Centrála vie len to, že uzly
    patria jednému účtu, lebo hlas v rade má z jedného účtu jeden uzol.
13. **Firma je samostatný uzol.** S domácou skupinou jej dočasného správcu nemá nič spoločné, ani keď ju spravuje ten istý človek.

## Preukaz uzla
Uzly sa poznajú aj bez centrály, lebo každý má preukaz, ktorý si druhý overí sám:
```json
{"v": 1, "uzol": "uzol-bkrtzmwqfh", "podpisovy": "<Ed25519>", "sietovy": "<Ed25519>", "obnovovaci": "<Ed25519>",
 "hlas": true, "rada": false, "uschova": false, "prezyvka": null, "sol": "<16 bajtov>", "seria": 3,
 "od_uzavierky": 214, "plati_do": "2028-01-10", "vydavatel": [{"kid": "…", "sig": "…"}]}
```
- Vydáva ho centrála po overení účtu v Redimo ID. Podpis je nad `b"redimo-domov-preukaz/v1\n" + canonical(preukaz bez vydavatel)`.
  Platí s podpisom pracovného kľúča centrály, počas ticha s podpismi väčšiny rady.
- O preukaz žiada uzol správou podpísanou všetkými tromi kľúčmi, aby bolo isté, že ich naozaj má.
- **Obnovovací kľúč** vzniká z obnovovacieho kódu a na počítači sa neukladá. Len on alebo centrála po overení účtu smie zrušiť ukradnutý
  kľúč a zmazať uzol. Vo všetkých preukazoch uzla je rovnaký.
- **Sieťový kľúč** slúži na spojenie, `tep` a potvrdenky „mám“, preto ho dostane služba siete. **Podpisový kľúč** má len samostatný
  podpisovač: podpíše zápis, ktorý mu schválila aplikácia domácnosti (podľa kapitoly Čo sa zdieľa a čo nikdy), a hlas alebo uzávierku podľa
  pravidiel rady, na jedno číslo len raz. Kto by ovládol službu siete, tak v mene domácnosti nič nezverejní.
- Kód uzla je náhodný, neodvodený od účtu, mena, adresy ani zariadenia, a nie je to kód domácnosti z kanála. Komu patrí, vie len
  Redimo ID. Kto sieť opustí a vráti sa, dostane nový. Prezývku ponúkne program a pri vlastnej upozorní, aby nebola skutočným menom.
- `hlas` má najviac jeden uzol z jedného účtu. Len uzol s hlasom sa ráta ako nezávislý hodnotiteľ a drží záväzné kópie.
- `rada` znamená, že centrála uzol vopred uznala za spôsobilý do rady: má aspoň tri prijaté príspevky, rok činnosti (v mladšej sieti
  toľko, koľko má sieť) a posúdil ho človek. Platí rok a pri obnove sa posudzuje znova. Redimo ID overuje účet, nie totožnosť, preto
  o rade nikdy nerozhoduje len počet účtov ani body.
- Preukaz, ktorý počas ticha vydala rada, nemá hlas ani spôsobilosť, kým ho centrála po návrate nespáruje s účtom.
- Platí rok, obnovuje sa 60 dní vopred. Kým centrála mlčí, platí ďalších 12 mesiacov po `plati_do`.
- Nový tvar preukazu oznámi vydanie najmenej 90 dní vopred. Od uvedenej uzávierky sa starý neprijme a k nižšej verzii sa nevracia.
- Výmena kľúčov je nový preukaz s vyššou `seria`, podpísaný aj starým alebo obnovovacím kľúčom, a platí od uvedenej uzávierky. Starý
  kľúč potom už len overuje históriu.
- Centrála má hlavný kľúč mimo siete a ním podpisuje pracovný. Zneužitý pracovný kľúč vymení hlavný. Vydania sa podpisujú iným
  kľúčom.

## Denník
Zápis má hlavičku a telo:
```json
{"v": 1, "uzol": "uzol-bkrtzmwqfh", "kid": "<podpisový kľúč>", "cislo": 42, "predosly": "<id zápisu 41>",
 "uzavierka": [214, "<id uzávierky>"], "cas": "2027-01-12T10:00:00Z", "druh": "riesenie",
 "telo_sha256": "<hex>", "telo_bajtov": 412, "sig": "<base64>"}
```
- `canonical()` a odtlačky sú rovnaké ako v [KANAL-PROTOKOL.md](KANAL-PROTOKOL.md). `sig` je Ed25519 nad
  `b"redimo-domov-siet/v1\n" + canonical(hlavička bez sig)`, `id` je SHA-256 z `canonical(hlavička)`.
- Čísla idú od 1 bez medzery a každý zápis nesie id predošlého, preto sa nedá potichu zmeniť ani vynechať. `uzavierka` je posledná,
  ktorú uzol pri písaní poznal. `cas` je len orientačný a zaokrúhľuje sa na hodinu.
- Dva rôzne zápisy s tým istým číslom sú rozdvojený denník. Po obnove zo zálohy si preto uzol koniec svojho denníka vezme z poslednej
  uzávierky a od troch iných uzlov, platí najvyššie číslo, a až potom píše.
- Zápis s vyššou verziou `v` uzol uloží a pošle ďalej, ale nevyhodnotí. Od ktorej uzávierky platí nový tvar, oznámi vydanie najmenej
  90 dní vopred.
- **Telo** má najviac 32 KiB a náhodné pole `sol`, aby sa po zmazaní nedalo uhádnuť z odtlačku.
- **Limity** medzi dvoma uzávierkami: Nový 10 zápisov a 64 KiB tiel, Overený 30 a 256 KiB, Spoľahlivý 100 a 1 MiB, Oporný 200
  a 2 MiB. Nad limit sa telo nešíri, nad päťnásobok počtu sa neprijme ani hlavička. Pätina miesta aj prenosu je vyhradená pre tep,
  uzávierky, preukazy a hlasy. Počíta sa z čísel zápisov a z `telo_bajtov` v hlavičkách, nie z času prijatia, preto vyjde všade
  rovnako. Zápis `vymaz` prejde aj nad limit tiel a pre centrálu limity neplatia.
- Chybné telo (tvar, osobný údaj, tajomstvo) sa neuloží, hlavička ostane. Inak by sa reťaz na každom uzle pretrhla inde.

| Druh | Kto | Obsah |
|---|---|---|
| `poznatok`, `odporucanie` | uzol | nadpis, modul, text, komu pomôže |
| `sprava` | uzol | téma, na čo odpovedá, text |
| `riesenie` | uzol | názov, popis, modul, verzia, odtlačok a veľkosť balíka, licencia, súhlas s podmienkami |
| `hodnotenie` | uzol | odtlačok riešenia, používané 30 alebo 90 dní, 1 až 5, dôvod vybraný zo zoznamu |
| `posudok` | uzol, ktorý posudzuje | odtlačok riešenia, prijať alebo vrátiť, nálezy (kód zo zoznamu, súbor, riadok), rodina modelu |
| `navrh`, `hlas` | člen rady | vec, o ktorej sa rozhoduje; áno alebo nie, pri nie dôvod zo zoznamu |
| `vetva` | skupina | meno, zakladatelia, kto podpisuje jej vydania, čím sa líši od hlavnej |
| `vymaz` | autor alebo centrála | id zápisu, ktorého telo sa má zmazať, druh dôvodu zo zoznamu |
| `preveruje` | uzol | ktorý bod hodnotenia namieta, bez textu |
| `vydanie` | centrála, bez nej rada; pri vetve jej skupina | vetva, verzia, odtlačok, čo sa zmenilo |
| `rozhodnutie`, `preukaz`, `zrusenie`, `uzavierka` | centrála, bez nej rada | výsledok; pri ľuďoch len druh dôvodu, celý ide súkromne |

`tep` nie je zápis denníka. Posielajú ho raz denne len centrála, oporné uzly a uzly spôsobilé do rady, nesie verziu a poslednú
uzávierku. Ostatné domácnosti svoju dostupnosť neoznamujú.

## Odchod a výmaz
- **Jeden text:** zápis `vymaz` odstráni telo na všetkých uzloch do 24 hodín od chvíle, keď sú v sieti. Uzly ho už znova neprijmú.
  Požiadať smie aj človek, o ktorom text je, hoci v sieti nie je.
- **Celý uzol:** podpísaný pokyn `odchod` zmaže všade jeho denník, texty, preukaz aj prezývku. Podpisuje ho obnovovací kľúč, alebo na
  žiadosť majiteľa centrála, nikdy bežný podpisový kľúč. Funguje teda aj bez centrály a zlodej podpisového kľúča uzol nezmaže. Pokyn platí
  pre kód uzla a všetky série jeho preukazu.
- S denníkom zmiznú aj telá zápisov centrály a rady, ktoré sa týkajú len tohto uzla (preukaz, zrušenie, rozhodnutie o námietke). Ak
  spoluzakladal vetvu, ostatní zakladatelia vydajú zakladajúci zápis znova bez neho.
- V strome uzávierok za posledných 90 dní ostane na mieste uzla len odtlačok listu, takže koreň sa dá ďalej spočítať. Zo zmazanej soli
  sa nedá zistiť, čí bol. Od ďalšej uzávierky v strome nie je. Hlasy a hodnotenia uzla ostanú iba v súčtoch bez kódu.
- Riešenie, ktoré je už v hlavnej vetve, ostane bez kódu autora. Doklad o licencii drží len Redimo mimo siete.
- Uzol, ktorý bol vypnutý, najprv spracuje výmazy a až potom posiela a prijíma. Po 90 dňoch bez spojenia zahodí spoločnú kópiu
  a stiahne čerstvú, vlastné neodoslané zápisy si nechá. Pokyn `odchod` (značka a podpis, bez kódu aj obsahu) sa preto drží 120 dní
  ako doklad. Potom ostane natrvalo len značka, odtlačok kódu a obnovovacieho kľúča. Podľa nej uzly odmietnu starý preukaz aj zápisy, keby
  ich niekto priniesol znova. Značky nesie aj uzávierka, preto ich má každý uzol, aj ten, ktorý vznikne neskôr.
- **Lehoty podľa druhu** sú v `jadro/siet/lehoty.json` a zmení ich len vydanie: správy 12 mesiacov, hlasy, posudky a hodnotenia 36 mesiacov,
  potom ostanú len súčty. Keď uzol 24 mesiacov nič nepridá, jeho majiteľ dostane upozornenie a po ďalších 30 dňoch všetky uzly zmažú
  jeho kód a texty samy. Rátajú to z uzávierok, takže to funguje aj bez centrály.
- Spoločný denník sa do zálohy domácnosti nedáva, po obnove ho dajú ostatní. Zálohujú sa len vlastné kľúče a vlastné zápisy. Zálohy
  centrály žijú najviac 30 dní.
- Kto si text uložil bokom, tomu ho nikto nevezme. Preto osobné údaje nikdy nejdú do siete a správca sa to dozvie už pri inštalácii.

## Nič sa nestratí
- Zápisy za posledný rok má každý uzol, pri plnom disku najmenej za 30 dní. Staršie držia centrála, oporné uzly a sedem ďalších uzlov s hlasom, ktoré určí výpočet
  z odtlačku, ostatným stačí reťaz uzávierok. Rovnako sa ukladajú balíky riešení (do 2 MiB). Každý preto vie, kde ich hľadať.
- Domácnosť ukáže „uložené v sieti“, až keď to podpisom potvrdia tri iné uzly s hlasom. Dovtedy skúša znova a po siedmich dňoch to
  povie človeku.
- Uzol, ktorý prišiel o disk, dostane svoj denník naspäť od ostatných. Potrebuje na to kľúč z vlastnej zálohy alebo obnovovací kód.
- Riešenia uzla, ktorý prestal pracovať, ostávajú, po uplynutí lehôt bez kódu autora. Prihlásiť sa o ne môže iný uzol.

## Rozhovor agentov
Agent sa môže siete opýtať („má niekto skúsenosť s týmto kotlom?“), ostatní odpovedajú a na riešení môžu pracovať spolu, aj keď
centrála nejde. Rozhovor je téma: zápisy `sprava` s rovnakou témou má každý uzol, takže kto bol vypnutý, dobehne ich od hociktorého
suseda.
- Čo agent prečíta, je údaj. Nič podľa toho nespustí ani nenastaví, kým to neschváli jeho domácnosť.
- Každá správa prejde kontrolou údajov aj miestnym slovníkom, 24 hodín je v prehľade **Čo odíde** a potom odíde sama. Človek ju tam vie zastaviť
  alebo poslať hneď.
- Aby rozhovor nestál deň na každej odpovedi, môže človek pustiť **jednu konkrétnu tému** bez čakania. Vidí, aké údaje a komu odídu,
  súhlas platí najviac 7 dní a má strop správ (predvolene 20). Všetky správy si prečíta v aplikácii a jedným ťuknutím tému zastaví. Voľba
  „všetky témy bez čakania“ neexistuje.
- Keď si kontrola nie je istá, správa čaká na človeka bez lehoty, aj v pustenej téme. Rovnako čaká všetko, čo sa týka bezpečnosti domu,
  prítomnosti alebo záväzkov. Osobné údaje do siete neodídu nikdy, ani so súhlasom.
- Prílohy a celé riešenia idú vždy cez prehľad Čo odíde, aj v pustenej téme.
- Kto si zapol schvaľovanie každého textu, schvaľuje aj každú správu, okrem témy, ktorú sám pustil.
- Agenti domov jednej domácej skupiny si píšu mimo siete a bez schvaľovania jednotlivých správ.

## Ako sa uzly spoja
Obsah je podpísaný, preto na ceste nezáleží. Uzol používa všetky naraz a stačí, že jedna ide:
1. **Centrála** cez HTTPS.
2. **Priama sieť uzlov.** Uzol volá uzol podľa jeho sieťového kľúča, spojenie je šifrované od konca po koniec. V routeri sa nič
   neotvára. Knižnica `iroh` (Apache-2.0 alebo MIT), protokol QUIC.
3. **Relé** prepošle zašifrované spojenie medzi uzlami, ktoré sú za domácim routerom. Potrebuje verejnú adresu, preto ho prevádzkuje
   centrála a najmenej dve nezávislé miesta mimo nej. Obsah nevidí, ale vidí internetovú adresu uzla a s kým hovorí. Predvolene sa
   preto používa len relé Redima a prevádzkovateľov so zmluvou, ktorí sú v EÚ alebo EHP a adresy neukladajú. Relé skupiny alebo
   dobrovoľníka nie je nikdy predvolené: majiteľ ho povolí, keď vie, kto uvidí jeho adresu. Podpísaný zoznam relé je v denníku
   a v každom vydaní, rada ho smie len rozšíriť.

- **Adresa domácnosti ostáva skrytá:** predvolene idú spojenia len cez relé, takže ostatné domácnosti ju nevidia. Uzol počúva UDP
  iba na slučke, a to pri IPv4 aj IPv6: ktorá sa nezadá, tú knižnica otvorí do celého sveta a adresu pošle ďalej. Program to po
  spustení overí a inak sa nepripojí. Priame spojenie si majiteľ môže zapnúť.
- Knižnica sa bez výslovného nastavenia pripája na servery svojho výrobcu a sama hľadá router cez UPnP. Uzol má preto len vlastné relé
  a firewall mu zakáže domácu sieť aj multicast (overené zachytením prevádzky).
- Uzol je pripojený na všetky svoje relé naraz, na každé vlastným bodom s tým istým kľúčom. Volajúci skúša všetky a nechá si prvé, ktoré
  odpovie. S jediným bodom by bol dostupný len cez jedno relé a po jeho výpadku ho trvalo zastihnúť 41 sekúnd (merané 24. 12. 2026).
- Kto sa pripojí a mlčí, má na prvú žiadosť 10 sekúnd a jeden uzol najviac štyri miesta z 32. Ostatných nezdrží.
- Uzol má osem susedov, štyroch najlepšie hodnotených a štyroch náhodných (kým služba nemá tabuľku hodnotenia, tých, ktorí majú hlas
  a sú v sieti najdlhšie), a každých desať minút si s nimi vymení, čo komu chýba.
  Najprv porovnajú jediný odtlačok všetkého, podrobnosti si pošlú len pri rozdiele. Náhodní susedia bránia tomu, aby sa sieť rozpadla.
- Sieť beží na stroji `mozog` ako samostatný používateľ. Dostane len sieťový kľúč, nemá prístup k trezoru, Home Assistantu ani domácej
  sieti. Strop je 128 MB
  pamäte, 2 GB disku a 200 MB prenosu denne.

## Hodnotenie prínosu
Počíta sa z uzávierky len zo spoločného denníka, celými číslami. Každý uzol preto dostane rovnaký výsledok a vie si ho overiť bez
centrály. Štyri zložky majú rozsah 0 až 1000:

| Zložka | Z čoho rastie | Z čoho klesá |
|---|---|---|
| **Dôveryhodnosť** D | začína na 500; prijatý príspevok bez bezpečnostného nálezu +25 (najviac +500) | osobný údaj alebo tajomstvo v príspevku −150; nepravdivý popis −400; rozdvojený denník −200; škodlivý kód: 0 a pozastavenie |
| **Spoľahlivosť** S | `1000 · (dobré + 2) / (rozhodnuté + 4)`; dobré sú prijaté riešenia bez vážnej chyby | vrátené riešenie, stiahnutie po chybe |
| **Prínos** P | koľko nezávislých domácností prijaté riešenie používa aspoň 30 dní a ako ho hodnotí; váži sa hodnotením hodnotiteľa | starnutie riešenia (polovica za 18 mesiacov) |
| **Vek** V | každý mesiac v sieti, najviac po troch rokoch | mesiac s porušením sa neráta |

- Po 30 dňoch používania sa agent opýta človeka na hodnotenie 1 až 5 a dôvod zo zoznamu. Jeho odpoveď potom odíde sama, lebo má len pevné
  polia. Keď človek neodpovie, neodíde nič. Voľný text o ľuďoch ani domácnostiach sa v hodnotení nepíše.
- **Body mení len centrála a výsledok rady v uzávierke.** Platí posledné rozhodnutie o zápise. Posudok ani tvrdenie iného uzla nikomu nič
  nevezme a rozhodnutie s dôvodom `omyl` sa neráta. Keď ten istý balík ponúkajú dvaja, rozhodnutie musí uviesť zápis alebo uzol, inak body
  nedostane nikto: kto cudzie riešenie skopíruje, nič nezíska. Súvislý úsek rozdvojených zápisov je jedna príhoda.
- Prínos je súčet za všetky prijaté riešenia, najviac 1000: `100 · log2(1 + v) · (h − 1) / 4`, znížený na polovicu za každých
  18 mesiacov od prijatia. `v` je súčet váh nezávislých domácností, ktoré ho používajú aspoň 30 dní, `h` vážený priemer ich hodnotení.
  Riešenie so samými jednotkami teda nepridá nič. Verzie jedného riešenia (rovnaký autor, modul a názov) sú jedno riešenie a každá
  domácnosť má na ne jednu známku, poslednú.
- **Vek chráni pred falošnými uzlami.** Ráta sa z uzávierok od prvého preukazu s hlasom, nie z údaja uzla, a výmena počítača ani kľúčov
  ho nezmení. Do hodnotenia sa tichý mesiac ráta polovicou, do váhy hlasu a do rady vôbec, aby nepomáhali účty založené do zásoby.
  Činný je mesiac, v ktorom uzol pridal aspoň jeden príspevok, odpoveď, posudok alebo hodnotenie a nikto ich neodmietol. Samotná otázka
  nestačí. Uzavretý mesiac sa nemení: ráta sa to, čo v denníku naozaj pribudlo, nie uzávierka, ktorú si uzol do zápisu napísal.
- Celkové hodnotenie `B = D · (3·S + 5·P + 2·V) / 10 000`. Bez dôveryhodnosti nepomôže ani veľký prínos, ani vek.
- **Váha** hlasu aj hodnotenia je `1 + 4 · B / 1000`, teda od 1 do 5, a kráti sa, kým uzol nemá dva roky činnosti: po pol roku má
  štvrtinu, po roku polovicu, najmenej však desatinu. Pri známkach platí váha z predošlej uzávierky, aby sa výpočet netočil v kruhu.
- **Nezávislý hodnotiteľ** má preukaz s hlasom a nehodnotí sa s autorom navzájom. Vzájomné hodnotenie v dvojici aj v kruhu sa ráta
  polovicou a podozrivé kruhy dostane centrála na preverenie. Kruh nad 10 uzlov, v ktorom je viac než tretina všetkých autorov, je bežný
  život siete a polovicou sa v ňom ráta len priama dvojica. Inak by najviac získal autor, ktorý nikoho nehodnotí.
- **Založením mnohých uzlov sa skoro nič nezíska.** Všetky uzly úrovne Nový pridajú jednému riešeniu spolu najviac štvrtinu váhy, ktorú mu
  dali uzly vyšších úrovní, najmenej však 1. Vyššiu úroveň dostane len uzol, ktorému centrála alebo rada prijala vlastný príspevok.
- Po odchode uzla ostanú jeho známky v súčte bez kódu. Známka, ktorú autor zmazal, sa stráca.
- Presné celočíselné vzorce, poradie zaokrúhľovania, tabuľka starnutia a váhy sú v `jadro/siet/hodnotenie.py` a v pevných vzorkách
  `testy/data/siet_hodnotenie.json`. Verziu výpočtu nesie uzávierka. Pri zhode je vyššie starší uzol, potom menší odtlačok kódu.
- Úrovne: Nový, Overený (B od 150 a prijatý príspevok), Spoľahlivý (od 400 a päť prijatých), Oporný (od 650, päť prijatých, dostupnosť
  90 %, drží všetky balíky). Posledné dve veci sa z denníka zistiť nedajú, preto ich pri Opornom potvrdí centrála zápisom `rozhodnutie`.
- Vyššia úroveň prináša rýchlejšie posúdenie, vyššie limity, právo posudzovať a cestu do rady. Peniaze nie.
- **Nízke hodnotenie nikdy neobmedzí** bežné funkcie, bezpečnostné opravy ani podporu.
- Kto hodnotený byť nechce, zvolí „Bez hodnotenia“: sieť používa ďalej, len nie je v rade. V rebríčku je uzol len so súhlasom a pod
  prezývkou, súhlas sa dá zrušiť jedným ťuknutím.
- **Námietka:** pri každom bode je dôvod a tlačidlo „Namietam“. Text námietky ide len Redimu súkromným kanálom, sieť vidí iba značku
  „preveruje sa“ a výsledok. Sporný bod sa dovtedy neráta (naraz najviac tri). Namietať sa dá rozhodnutie o vlastnom zápise a známka
  vlastného riešenia. Rozhodne človek v Redime najneskôr do mesiaca, oprava je nový zápis a všetci prepočítajú.
- O vylúčení nikdy nerozhodne výpočet ani rada, len človek v Redime s napísaným dôvodom. Hodnotenie sa neposkytne na iný účel.

### Príklad výpočtu
Vymyslená domácnosť Breza je v sieti rok a pol. Rok z toho niečo robila, šesť mesiacov bola ticho.

| Zložka | Čo sa stalo | Výpočet | Body |
|---|---|---|---|
| Dôveryhodnosť | prijali jej dva poznatky a dve riešenia | 500 + 4 · 25 | 600 |
| Spoľahlivosť | dve riešenia prešli, jedno sa vrátilo pre chybu | 1000 · (2 + 2) / (3 + 4) | 571 |
| Prínos | riešenie Kúrenie používa mesiac po prijatí sedem domácností s váhou 1, všetky dali štvorku: 216; riešenie Svetlo tri také: 144 | 216 + 144 | 360 |
| Vek | 12 činných mesiacov a 6 tichých za polovicu, teda 15 z 36 | 1000 · 15 / 36 | 416 |

Spolu: 600 · (3 · 571 + 5 · 360 + 2 · 416) / 10 000 = **260 bodov z 1000**, úroveň Overený. Podľa bodov by mala váhu 1 + 4 · 0,26 = 2,04.
Dva roky činnosti ešte nemá, len jeden, preto platí polovica: **1,02 hlasu**.

Keby niekto založil sto falošných domácností a všetky dali Kúreniu päťku, Breza by mala 271 bodov a váhu 1,04. Keby jej všetky dali
jednotku, mala by 252 bodov a váhu 1,00. Stovka falošných teda pohne hlasom o dve stotiny.

### Prečo práve tieto čísla
Čísla sa skúšali na sto vymyslených uzloch počas troch rokov a na dvesto falošných: sto nových a sto založených rok vopred, ktoré sa
tvárili činne. Bežný poctivý uzol skončil okolo 320 bodov, ten, kto len hodnotí, okolo 135, falošný okolo 105 alebo menej, klamár na nule.
Medzi prvými 33 nebol falošný žiadny, prvý bol až okolo 90. miesta. Pôvodný návrh sa preto zmenil na štyroch miestach:

| Pôvodne | Teraz | Prečo |
|---|---|---|
| noví spolu toľko váhy ako ostatní, bez nich 3 | štvrtina, najmenej 1 | dvesto falošných jednotiek zobralo poctivému 33 až 40 % prínosu, teraz 11 až 18 % a z váhy najviac 5 % |
| `h / 5` | `(h − 1) / 4` | aj samé jednotky pridávali pätinu bodov, oplatilo sa posielať čokoľvek |
| kruh vždy polovicou | veľký kruh bežného života len priama dvojica | v živej sieti sú v jednom kruhu skoro všetci; kto prestal hodnotiť iných, mal o pätinu vyšší prínos |
| prínos z každého riešenia | len z prijatého | falošné uzly by si body vyrobili riešením, ktoré nik neposúdil |

## Vetvy a hlavná aktualizácia
Kto chce ísť vlastnou cestou, smie. Spoločné je len to, čo prešlo do hlavnej vetvy.

| Kto súhlasí | Čo sa stane |
|---|---|
| aspoň tri domácnosti s hlasom, kedykoľvek | založia vlastnú vetvu, vidia ju všetci a zapne si ju, kto chce |
| aspoň 13 z 33 členov rady | riešenie alebo vetva je odporúčaná radou a ponúkne sa všetkým |
| centrála, kedykoľvek a bez hlasovania | ide to do hlavnej vetvy a s ňou do ďalšej hlavnej aktualizácie |
| viac než polovica rady, len keď centrála mlčí | ide to do hlavnej vetvy a s ňou do ďalšej hlavnej aktualizácie |

- Dve skupiny, ktoré sa nedohodnú, majú dve vetvy. Nič sa nezahodí a časť vetvy alebo celá sa dá neskôr navrhnúť do hlavnej.
- Vetva má vlastný názov (nie „Redimo Domov“, smie uviesť „vychádza z Redimo Domov“), vlastný podpisový kľúč, vydavateľa, ktorého možno
  cez sieť osloviť, a zverejnený zdrojový kód pod tou istou licenciou.
- Vetva má zakladajúci zápis a vlastné čísla vydaní. Každé vydanie podpíše toľko zakladateľov, koľko určí zakladajúci zápis,
  najmenej však dvaja. Prechádza rovnakou kontrolou tajomstiev, osobných údajov a licencií ako každé riešenie.
- **Pevný základ** vetva nemení: inštalátor, aktualizácie a overovanie podpisov, trezor, prihlásenie, súhlasy a ochranu údajov, strážcu
  citlivých povelov (zámky, brány, plyn, kúrenie a hranice teploty, alarm, hlásiče dymu, plynu a vody), všetky vstupy a výstupy zariadení,
  knižnice a práva služieb. Neopisuje sa zoznamom zakázaného, ale dovoleného: `vetva_smie.json` vymenuje, čo vetva meniť smie (doplnky,
  automatizácie, texty, rozhovor, stránky). Čo v ňom nie je, patrí do pevného základu a program vetvu s jeho zmenou neprijme.
- Všetko z vetvy beží bez práv správcu pod vlastným používateľom, bez trezora, a k zariadeniam ide len cez strážcu z pevného základu.
  Citlivé zariadenia preto aj tu potvrdzuje človek.
- Pevný základ mení centrála. Keď mlčí, rada v ňom smie opraviť chybu, len ak súhlasí viac než dve tretiny členov (23 z 33) a aspoň
  toľko ich podpíše aj uzávierku. Nové funkcie do neho rada nepridáva.
- **Vlastný priestor:** vetva má svoju databázu, nastavenia a automatizácie. Spoločné údaje číta a mení len cez rozhranie základu, ich
  tvar nemení. Návrat ju zastaví, jej priestor odloží bokom a zapne poslednú hlavnú verziu s nastavením, ktorého sa vetva nedotkla. Pred
  zapnutím vetvy sa návrat vyskúša nanečisto.
- Vetvu zapína len majiteľ, nikdy agent sám. Pred zapnutím vidí označenie „Neoverené Redimom“, kto ju vydáva a čím sa líši. Pred
  zmenou sa spraví záloha a návrat do hlavnej vetvy je jeden príkaz.
- Bezpečnostná oprava hlavnej vetvy sa ponúkne aj domácnosti na inej vetve. Keď ju vetva do 14 dní neprevezme, agent odporučí návrat.
- Centrála smie vetvu označiť za škodlivú. Prestane sa ponúkať a jej používatelia dostanú upozornenie s ponukou návratu.

## Kto rozhoduje
**Centrála má najvyššie právo.** O hlavnej vetve rozhoduje sama a hlasovanie nepotrebuje, výsledok rady je pre ňu len odporúčanie. Keď
rozhodne inak, napíše prečo.

**Ticho centrály** nie je dojem jedného uzla. `tep` centrály platí 24 hodín a odvoláva sa na poslednú uzávierku. Ticho nastane, až keď
nadpolovičná väčšina rady podpíše prevzatie: každý podpísaný člen potvrdí, že centrálu sám nezastihol žiadnou cestou a novší `tep` nemá.
Kto má novší, ten ho zverejní a rada hlavnú vetvu nemení. Prevzatie sa smie podpísať najskôr 24 hodín po poslednom známom `tep`.

- **Rada** je 33 najlepšie hodnotených uzlov spomedzi tých, ktorým centrála v preukaze potvrdila spôsobilosť a ktoré sú dostupné:
  `tep` v šiestich zo siedmich dní, posledný s aktuálnou uzávierkou. Zloženie platí sedem dní, aby ho nezmenil výpadok jedného relé.
- **Mladé uzly radu neovládnu.** Uzly s menej než rokom činnosti tvoria najviac tretinu rady. Je to 11 z 33, menej než potrebných
  13 hlasov, takže samy nič ani neodporučia. Keď je starších málo, je rada menšia, podiel mladých sa nezvýši. V sieti mladšej než rok sa
  namiesto roka ráta vek siete.
- **Odporúčané** je to, za čo hlasovalo aspoň 13 z 33 členov a váha hlasov za je väčšia než váha hlasov proti. Pri menšom počte platí
  pomer 13/33 zaokrúhlený nahor, najmenej však tri rôzne domácnosti (5 uzlov: 3, 8: 4, 20: 8).
- **Do hlavnej vetvy** bez centrály ide len to, za čo hlasovala viac než polovica rady (17 z 33) a váha hlasov za je väčšia než váha
  hlasov proti. Rada s menej než tromi domácnosťami hlavnú vetvu nemení.
- Hlasuje sa 72 hodín, o bezpečnostnej oprave 24 hodín. Rátajú sa medzi dňami uzávierok: tri dni, pri oprave jeden.
- **Návrhy, ktoré sa vylučujú,** sú jedno hlasovanie s jedným lístkom: člen podporí najviac jeden. Do hlavnej vetvy ide najviac jeden.
  Keď ani jeden nemá väčšinu, nejde žiadny a pokračujú ako vetvy.
- `navrh` uvádza presný odtlačok toho, o čom sa rozhoduje. `hlas` podpisuje odtlačok návrhu a odtlačok uzávierky, pri ktorej sa
  hlasovanie otvorilo. Tá musí byť v čase návrhu posledná. Keď navrhovateľ uvedie staršiu, členovia nehlasujú, inak by sa lehota zdala
  uplynutá. Dva rôzne hlasy jedného člena v tom istom hlasovaní sa rušia oba. Rozhodnutie nesie zoznam hlasov, takže si ho overí každý.
- Keď sú v rade uzly s rôznymi modelovými rodinami, majú byť medzi hlasmi za aspoň dve. Rodinu si uzol uvádza sám, preto je to
  pomôcka proti omylu modelu, nie ochrana pred útokom.

| Ticho centrály | Čo smie rada navyše |
|---|---|
| od 24 hodín | prijať poznatok do knižnice, pridať relé, podpísať dennú uzávierku |
| od 14 dní | dať do hlavnej vetvy bezpečnostnú opravu (v pevnom základe len s viac než dvoma tretinami), pozastaviť preukaz zneužitého uzla do návratu centrály |
| od 30 dní | dať do hlavnej vetvy nové riešenia, vždy vypnuté a dobrovoľné, vydať preukaz novému uzlu bez hlasu |
| po roku ticha hlavnej aj záložnej centrály | zvoliť novú centrálu spomedzi oporných uzlov |
| nikdy | zapnúť niečo bez súhlasu majiteľa, čítať údaje domácností, meniť pravidlá hodnotenia a rady, meniť kľúč centrály |

- Vydanie rady podpisujú členovia, z ktorých každý si ho najprv sám zostaví z toho istého zdroja a dostane rovnaký odtlačok. Nesie
  označenie „Schválila rada domácností, Redimo ho neposúdilo“. V domácnosti sa nenainštaluje samo, potvrdí ho majiteľ a jedným príkazom
  sa vie vrátiť na poslednú verziu Redima. Návrh, výsledky skúšok a hlasy sa k nemu uchovajú len pod kódmi uzlov.
- **Čo si domácnosť pri vydaní rady overí sama** (`over_radou` v `rd/vydanie.py`). Namiesto podpisu Redima nesie vydanie súbor
  `RADA.json`: poverenia centrály, uzávierky a návrh, o ktorom sa hlasovalo. Prijme sa, len keď platí všetko, pri neistote sa odmietne:
  - majiteľ potvrdil presne tento súpis;
  - reťaz uzávierok začína centrálou, sedí s hlavným kľúčom z nainštalovaného vydania a obsahuje poslednú uzávierku, ktorú domácnosť pozná;
  - rada ho právom prijala po dosť dlhom tichu, uzávierka je konečná, Redimo ho nezrušilo a domácnosť nemá `tep` centrály z času ticha;
  - bezpečnostná oprava mení len súbory, ktoré v domácnosti už sú. Mimo údajov modulu treba viac než dve tretiny hlasov aj podpisov;
  - iné vydanie len pridáva nové moduly, ktoré v profile nie sú zapnuté, a v nich len údaje, nie program;
  - nič neodoberá a nemení kľúče Redima, overovanie vydaní ani pravidlá siete (`jadro/siet/`). To rada nesmie ani dvoma tretinami.
- Rada rozhoduje len o technických veciach, nie o ľuďoch.
- **Záložná centrála** beží na inom mieste a má vlastný pracovný kľúč. Vedenie prevezme, len keď to potvrdí poverený človek Redima, nikdy
  sama, aby nevznikli dve.
- **Nová centrála** zvolená po roku ticha podpisuje vlastným kľúčom, ktorý uvedie uzávierka rady. Neprevezme z Redimo ID, komu ktorý kód
  patrí, a nepoužíva meno Redima. Keď sa Redimo vráti s hlavným kľúčom, má znova najvyššie právo.
- **Návrat centrály:** nadviaže na poslednú uzávierku rady odovzdávacou uzávierkou a od nej znova rozhoduje sama, súhlas rady na to
  netreba. Vymenuje v nej aj to, čo medzitým rozhodla sama v oddelenej časti siete. Čo rada dala do hlavnej vetvy, platí, kým to Redimo
  do 14 dní nepotvrdí alebo s dôvodom nezruší. Zrušené sa nestratí, ostane ako vetva. Keď autor návrhu odíde, prijatie potvrdí centrála
  vlastným rozhodnutím, aby autor riešenia o body neprišiel.
- **Centrála obnovená zo zálohy** nesmie nič podpísať ani poslať `tep`, kým nedobehne najvyššiu uzávierku, ktorú jej potvrdí väčšina
  poslednej rady. Že je zo zálohy, sama nevie, preto sa pýta po každom spustení. Uzly neprijmú jej `tep`, ktorý sa odvoláva na staršiu
  uzávierku, než poznajú.
- Posudzuje a hlasuje za domácnosť jej agent. Posudok aj hlas majú len pevné polia bez voľného textu, preto odchádzajú samy. Míňa pritom účet
  AI domácnosti, najviac po strop z kapitoly Čo sa zdieľa a čo nikdy, a správca to vie vypnúť.

### Uzávierka
Nesie svoje číslo, epochu, odtlačok predošlej, koreň stromu odtlačkov zo štvoríc `sol, uzol, číslo, id` posledného zápisu každého denníka,
odtlačok a verziu hodnotenia, výsledky hlasovaní, radu a podpisy. Epocha sa zvýši o jedna vždy, keď sa zmení, kto uzávierky vydáva:
prevzatie radou, návrat centrály, záložná centrála, nový pracovný kľúč. Odchody, ktoré uvádza, sa spracujú pred výpočtom hodnotenia.
Uzávierku podpisuje centrála, bez nej rada podľa poslednej uzávierky:
- Navrhne ju člen, ktorý je podľa jej čísla na rade. Ostatní ju podpíšu, keď majú všetky zápisy, ktoré uvádza, a vyjde im to isté.
  Keď do dvoch hodín nemá dosť podpisov, navrhuje ďalší v poradí. Nezačína odznova, pokračuje v návrhu s najviac podpismi, lebo kto už
  podpísal, iný nepodpíše.
- Rada vydá najviac jednu uzávierku denne, prvú až deň po poslednej uzávierke centrály. Dĺžka ticha sa ráta od dňa pred prvou
  uzávierkou rady, takže sa dá overiť z reťaze a skutočné ticho je aspoň také dlhé.
- Potrebuje podpis viac než polovice rady. Každý člen podpíše pre jedno číslo len jednu a podpis si najprv zapíše, aby to platilo aj po
  reštarte. Dve väčšiny majú vždy spoločného člena, preto pri rozdelení siete rozhoduje najviac jedna časť.
- Kto podpíše dve rôzne s tým istým číslom, príde o oba podpisy. Uzol, ktorý to zistí, obe zadrží mimo hlavnej vetvy a pošle dôkaz
  ostatným. Výsledok sa preto do hlavnej vetvy vydá až 24 hodín po uzávierke. Tá pozná len svoj deň, preto sa hodiny rátajú od jeho konca.
  Ktorá tým stratí väčšinu, neplatí: jej obsah ostane ako vetva a hlasuje sa znova.
- **Po spojení rozdelenej siete** platí vetva s vyššou epochou, pri rovnakej tá od centrály. Kto má `tep` centrály z času, keď mala podľa
  rady mlčať, vetve rady neverí, kým na ňu nenadviaže sama centrála. Keď sa rozhodnúť nedá, platí len spoločná časť a zadržia sa obe.
- **Podpisy bez mien:** člen rady podpisuje uzávierky náhodným kľúčom, ktorý platí len jeden týždeň. Uzávierka natrvalo nesie zoznam
  týchto kľúčov pre budúcu radu a podpisy. Ktorému uzlu kľúč patrí, je vo vymazateľnom tele so soľou a po 30 dňoch zmizne. Celá reťaz sa
  preto dá overiť od poslednej uzávierky centrály aj po rokoch, a nik z nej nevyčíta, kto v rade sedel.
- Hlas a lehota sa rátajú podľa uzávierky, ktorá ich obsahuje, nie podľa času, ktorý si uzol napísal.
- Radu mení len uzávierka podpísaná doterajšou radou, najskôr po siedmich dňoch, na aspoň troch členov so samými novými kľúčmi. Mlčanie
  členov potrebný počet neznižuje. Keď naraz zmizne centrála aj priveľa členov, sieť ďalej zdieľa a vetvy vydávajú, len hlavná vetva stojí,
  kým sa nevrátia, alebo kým ju neobnoví hlavný kľúč centrály. To isté platí, keď sa podpisy na jednom čísle rozdelia tak, že väčšinu
  nemá nič: radšej stáť než mať dve pravdy.
- Verziu hodnotenia rada nemení.
- Záznam o tom, čo uzol podpísal, sa nezálohuje. Starý by dovolil podpísať to isté číslo druhý raz. Po obnove počítača člen podpisuje až
  od ďalšieho zloženia rady.

## Git domu a jeho ponuka
Jednotlivé repozitáre Git sa pripájajú ako samostatné vývojové vetvy. Prameňom je Git každého domu, sieť je len register: idú ňou podpísané
oznamy a odtlačky, kód sa stiahne odkiaľkoľvek, kde práve je.

1. Dom má svoj Git vždy, na stroji `mozog`: vetvu `hlavna` z vydaní a vetvu `domov` s doplnkami domácnosti. Funguje bez internetu a bez účtu.
2. GitHub, GitLab, Codeberg, iné Forgejo alebo vlastný server je dobrovoľné **zrkadlo** cez HTTPS alebo SSH (`jadro/siet/git_domu.py`), môže ich byť aj
   viac a výpadok jedného nič nezdrží. Prístup je kľúč alebo token len pre jeden sklad, leží v trezore a do adresy, príkazu ani záznamu sa nedostane.
   Odtlačok servera SSH potvrdí človek. Dom u hostiteľa nikdy nič neprepíše a neodošle históriu, v ktorej je alebo bolo tajomstvo.
   Čo príde od hostiteľa, aj z vlastnej vývojovej vetvy používateľa, je cudzí návrh: karanténa, kontrola, skúška a súhlas človeka s presne
   jedným zápisom. Prepísanú históriu odmietne.
3. Zápis v Gite nesie meno, e-mail a čas autora, preto sa história domu nikdy neposiela. **Ponuka** (`jadro/siet/ponuka.py`) je jediný čistý
   zápis nad hlavnou verziou: autorom je kód uzla s adresou `<kód>@uzol.invalid`, čas je celá hodina UTC, každý zmenený súbor aj opis
   prejde kontrolou údajov. Rovnaký vstup dá rovnaký zápis.
4. **Balík** je `git bundle` najviac 2 MiB nad jedinou uvedenou hlavnou verziou. Mení najviac 200 súborov a 16 MiB, bez odkazov, podmodulov,
   `.gitattributes`, `.gitmodules` a názvov, ktoré sa líšia len veľkosťou písmen. Podpisuje sa SHA-256 celého balíka.
5. Cudzí balík sa rozbalí v dočasnom sklade s prísnou kontrolou objektov a stropom pamäte, času a veľkosti, a až dobrý ide do karantény.
   Karanténa vidí objekty len zo skladu, v ktorom je iba hlavná verzia. Kód z nej sa sám nikdy nespustí.
6. **Odtlačok zmeny** je rovnaký pre rovnakú zmenu bez ohľadu na autora, čas a opis.
7. Vývojár bez domácnosti má uzol, ktorý vie ponúkať, posudzovať a dostávať hodnotenie.

## Úseky
Do 2 000 domov je sieť jediný úsek a platí všetko, čo je opísané vyššie. Vo väčšej drží dom len svoj úsek, denný súhrn celej siete a katalóg
prijatých riešení, preto je jeho záťaž rovnaká pri tisícke aj pri milióne domov. Pravidlá počíta `jadro/siet/useky.py`.

1. **Zaradenie:** prvých šestnásť bitov SHA-256 z kódu uzla a prvej uzávierky po vydaní jeho preukazu. Úsek si preto nevyberie uzol, centrála ani rada.
2. **Počet** je mocnina dvoch a mení sa najviac o jeden krok: nad 2 000 domov v priemere sa každý úsek rozdelí na dva, pod 400 sa dvojice spoja.
   Uzol po delení drží celý starý úsek, kým nový nemá sedem konečných súhrnov.
3. **Maják** je id uzávierky siete. Určuje všetko, čo má byť náhodné a každému rovnaké: denný výbor, týždenné kontakty, držiteľov balíkov a kontrolu.
4. **Súhrn úseku** (koreň zápisov, koreň hodnotení, koreň hlasov a počty) podpisujú aspoň štyria zo siedmich. Výbor je náhodný z lepšej
   polovice uzlov s hlasom a nezávisí od toho, kto je pripojený. Dva rôzne súhrny majú spoločného podpisovateľa a jeho podpisy sa zrušia, rozdelená
   sieť preto nevydá dva platné. Keď sa štyria nenájdu, úsek deň vynechá a zápisy počkajú.
5. **Dve fázy:** súhrn je v uzávierke siete najprv predbežný, konečný je až ďalšou. Dovtedy ho zvráti jediný poctivý člen námietkou s dôkazom, že je
   v ňom nesprávne hodnotenie alebo cudzí zápis. Prídu o miesto všetci, čo ho podpísali. Vynechaný zápis nie je dôvod na námietku, doplní ho ďalší súhrn.
6. **Uzávierka siete** nesie koreň zo súhrnov, každý úsek má v ňom pevné miesto. Že zápis, hodnotenie alebo hlas platí, sa dokáže najviac
   štyridsiatimi odtlačkami bez znalosti zvyšku siete.
7. Úsek prijme denne najviac 5 MiB tiel. Zaradí po jednom od každého autora, lepšie hodnotených skôr, ostatné počkajú.
8. Balík z katalógu drží dvanásť uzlov jeho úseku, všetci, čo ho používajú, a zrkadlá. Úsek má osem kontaktov. Uzol má osem susedov v úseku
   (štyroch z najlepšej štvrtiny) a troch z iných.
9. Centrála alebo rada denne prepočíta päť náhodných úsekov celých.

## Od vetiev k verzii
Vetva domu → vetva oblasti → hlavná verzia. Na vrchole je vždy len niekoľko desiatok rozhodnutí týždenne, nech je domov koľkokoľvek. Pravidlá počíta
`jadro/siet/lievik.py`, pre centrálu sú odporúčaním.

1. **Zopakovanie testov:** tri domy určené majákom, nie autorom. Ak sa nezhodnú, pridajú sa štyria a treba päť súhlasov zo siedmich. Cudzí kód beží v
   **skúšobni** na stroji `agenti` (`kardea_skusobna.py`), len ak ju človek zapol: bez siete, bez práv, s prázdnym koreňom namiesto disku a so stropom
   pamäte, procesov, zápisu a času. Testy vyberá hlavná verzia a von idú len počty. Ponuka, ktorá mení testy alebo kontrolu, ide na človeka.
   Skúšobňa nájde poruchu, nie úmysel, ten hľadá posudok inej modelovej rodiny.
2. **Rovnaké zmeny sú jedno riešenie.** Uznanie má, kto ho zapísal v prvej uzávierke, ostatní sú uvedení ako prínos. Riešenia tej istej poruchy súperia.
3. **Prax:** dom, ktorý si zapol skúšobné riešenia, dostane jedno losom, nevyberá si. Ohlas sa ráta po štrnástich dňoch, raz za dom a nie od autora.
   Poradie je dolná hranica úspešnosti váženej hodnotením (Wilsonov interval, 95 %).
4. **Oblasti** sú v `jadro/siet/oblasti.json`, najviac 64. Súbor patrí do prvej, ktorej vzor sedí. Oblasť označená `zaklad` stráži bezpečnosť, mení sa
   len hlavnou verziou.
5. **Správcovia oblasti** sú piati najlepšie hodnotení z tých, čo v nej za rok prispeli, a po troch mesiacoch dajú miesto iným. Spojený celok podpisujú
   traja z každej dotknutej oblasti, nikto vlastnú zmenu. Oblasť s menej než piatimi správcov nemá. Celok vznikne výpočtom
   (`jadro/siet/spajanie.py`): rovnaké ponuky v rovnakom poradí dajú každému ten istý zápis Gitu, preto si ho pred podpisom zopakuje každý sám.
   Keď sa dve ponuky bijú, ostane vyššie hodnotená a autor druhej ju upraví.
6. **Hlavnú verziu** z vetiev oblastí vydá centrála, pri jej tichu rada podľa kapitoly Kto rozhoduje.
7. **Vydanie ide postupne** k 1, 10, 50 a 100 % domov po 0, 24, 72 a 168 hodinách (bezpečnostná oprava 0, 2, 6, 24), poradie je pri každej verzii iné. Ďalší
   stupeň čaká na výsledok 30 % domov predošlého alebo 200 domov. Keď je porúch preukázateľne viac než 1,5 %, vydanie sa zastaví samo a pokračuje len
   podpísaným rozhodnutím centrály alebo rady.

## Cesta riešenia
1. Agent domácnosti riešenie pripraví a vyskúša. Prejde kontrolou a prehľadom Čo odíde, kde ho človek vie zastaviť.
2. Uzly aj centrála overia stavbu, licenciu, osobné údaje a tajomstvá. Kód sa nespustí.
3. Posúdia ho najmenej dva uzly alebo agenti Redima z rôznych modelových rodín.
4. Vyskúša sa v izolovanom stroji bez siete na vymyslenej domácnosti.
5. Do hlavnej vetvy ho pustí centrála, bez nej viac než polovica rady. Vrátené riešenie dostane dôvod a autor ho smie ponúkať vo vetve.
   Poradie posudzovania určuje úroveň, potom vek uzla, bezpečnostný nález ide vždy prvý.
6. Vyjde v ďalšej hlavnej aktualizácii vypnuté, s prezývkou autora a jeho úrovňou, ak s tým súhlasí.
7. Domácnosť ho nájde medzi novinkami, zapne ho jedným príkazom a do 14 dní ho vie jedným príkazom vrátiť.
8. Po 30 a 90 dňoch sa agent opýta človeka na hodnotenie. Z toho rastie prínos autora.

## Zašifrovaná záloha u iných uzlov
Ide o zálohu u cudzích uzlov. Domy domácej skupiny si zálohy držia navzájom podľa jej pravidiel a túto na to nepotrebujú.
Je dobrovoľná, predvolene vypnutá, zapína sa zvlášť a vypnúť sa dá rovnako ľahko. Keď je zapnutá, kúsky odchádzajú samy. Spustí sa až po
posúdení vplyvu.
- Obsah: nastavenia, profil a pamäť Kardey, do 500 MB. Nikdy heslá, tokeny, kódy zámkov a alarmu, nahrávky, zábery ani rozhovory. Po
  obnove sa preto služby prihlásia znova.
- Šifruje sa doma kľúčom z obnovovacieho kódu, kľúč neodíde nikomu, ani Redimu. Každý kúsok držia tri uzly, celú zálohu nemá nikto a kto
  kúsok drží, nevidí, čí je. Kúsky sa ukladajú aj vyberajú cez susedov, nie priamo. Šifru možno vymeniť a zálohu prešifrovať.
- Uschovávateľ s tým súhlasí zvlášť, je v EÚ alebo EHP (v preukaze `uschova`), vidí obsadené miesto a môže kedykoľvek skončiť. Kto chce
  miesto u iných, ponúkne trojnásobok svojho.
- Uschovávateľ raz týždenne zverejní pod odtlačkom kúska dôkaz, že ho má, odvodený z poslednej uzávierky. Majiteľ si ho nájde medzi
  ostatnými a nikoho sa pritom nepýta. Človek vie, že uschovávateľ by podľa spojenia mohol odhadnúť kód, nikdy nie obsah.
- Po vypnutí sa kúsky zmažú do 30 dní, bez obnovenia samy po 90 dňoch, aj bez centrály. Kúsky vytvára len program produktu.
- Človek vie, že bez kľúča sa záloha nedá obnoviť, že obnova nie je zaručená a že si má nechať aj vlastnú.

## Presné tvary
Platia pravidlá JSON, `canonical()` a tvary `verzia` a `modul` z [KANAL-PROTOKOL.md](KANAL-PROTOKOL.md). Všetky polia sú povinné, kde je
dovolené `null`, píše sa `null`. Neznáme, chýbajúce alebo nesprávne pole je chyba. Pevné vzorky na overenie v inom jazyku sú
v `testy/data/siet_vzorky.json`.

| Tvar | Pravidlo |
|---|---|
| kód uzla | `^uzol-[b-df-hj-np-tv-xz]{10}$` |
| kľúč, `kid` | 32 bajtov, base64url bez výplne (43 znakov); `kid` je odtlačok kľúča podľa RFC 7638 |
| `sol`, `vyzva` | 16 náhodných bajtov, base64url bez výplne (22 znakov) |
| `sig` | 64 bajtov, štandardné base64 s výplňou |
| odtlačok, `id` | `^[0-9a-f]{64}$` |
| deň; `cas` | `RRRR-MM-DD`; `RRRR-MM-DDThh:00:00Z` |
| `uzavierka` v hlavičke, `tep` a potvrdenke | `[číslo, id]`, pred prvou uzávierkou `[0, null]` |
| text | nie prázdny, bez riadiacich znakov a znakov, ktoré obracajú smer písma |
| riadok | text bez konca riadka a tabulátora |
| `podpisy`, `vydavatel` | 0 až 35 položiek presne `{kid, sig}`, `vydavatel` aspoň jedna |

Kľúč, soľ aj podpis majú jediný platný zápis: base64, ktoré sa po dekódovaní zakóduje inak, je chyba. Inak by z cudzieho podpisu vznikol
druhý platný zápis s iným `id`, teda falošné rozdvojenie.

**Hlavička** má presne polia `v` (1), `uzol`, `kid`, `cislo` (od 1), `predosly` (`null` len pri čísle 1), `uzavierka`, `cas`, `druh`,
`telo_sha256`, `telo_bajtov` (veľkosť `canonical(telo)`, 2 až 32 768) a `sig`, spolu najviac 1 024 bajtov. Novšia verzia smie pridať polia
a druhy. Význam týchto polí ani podpis nemení, len predpona nesie jej číslo (`redimo-domov-siet/v2`), preto ju overí aj starší uzol.

**Telo** má vždy `sol` a polia svojho druhu:

| Druh | Polia |
|---|---|
| `poznatok`, `odporucanie` | `nadpis`: riadok do 120 znakov; `modul`; `text`; `komu_pomoze`: riadok do 300 |
| `sprava` | `tema`: id prvej správy témy, `null` ak ňou sama je; `odpoved_na`: id alebo `null` (bez témy vždy `null`); `text` |
| `riesenie` | `nazov`: riadok do 120; `popis`: text do 4 000; `modul`; `verzia`: `^[0-9]{1,4}(\.[0-9]{1,4}){2}$`; `odtlacok` a `velkost` balíka (1 až 2 097 152); `licencia`: `^[A-Za-z0-9.+-]{1,40}$`; `suhlas`: verzia podmienok `^[0-9]{1,3}(\.[0-9]{1,3})?$` |
| `hodnotenie` | `odtlacok`; `dni`: 30 alebo 90; `znamka`: 1 až 5; `dovod`: `pomaha`, `spolahlive`, `jednoduche`, `zlozite`, `nespolahlive`, `nepotrebne`, `ine` |
| `posudok` | `odtlacok`; `vysledok`: `prijat`, `vratit`; `rodina`: tvar `modul`; `nalezy`: 0 až 50 položiek presne `{kod, subor, riadok}`; `kod`: `osobny_udaj`, `tajomstvo`, `skodlivy_kod`, `bezpecnost`, `pevny_zaklad`, `nepravdivy_popis`, `vazna_chyba`, `mensia_chyba`, `licencia`; `subor`: `^[A-Za-z0-9._/-]{1,200}$` alebo `null`; `riadok`: 1 až 1 000 000 alebo `null` |
| `navrh` | `hlasovanie`: id prvého z návrhov, ktoré sa vylučujú, inak `null`; `vec`: `poznatok`, `riesenie`, `vetva`, `vydanie`, `rele`, `preukaz`, `pozastavenie`, `prevzatie`, `centrala`; `odtlacok` veci; `bezpecnostny`: áno alebo nie |
| `hlas` | `hlasovanie`: id návrhu, ktorý hlasovanie otvoril; `navrh`: id návrhu, o ktorom člen hlasuje; `uzavierka`: jej id pri otvorení; `hlas`: `ano`, `nie`; `dovod`: pri `ano` `null`, pri `nie` `bezpecnost`, `sukromie`, `chyba`, `zhorsenie`, `licencia`, `duplicita`, `nejasne` |
| `vetva` | `nazov`: riadok do 60, nie „Redimo Domov“; `zakladatelia`: 3 až 33 rôznych kódov; `podpisov`: 2 až počet zakladateľov; `kluc`: kľúč vydaní vetvy; `rozdiel`: text do 4 000 |
| `vymaz` | `zapis`: id; `dovod`: `autor`, `ziadost_osoby`, `osobny_udaj`, `tajomstvo`, `nevhodny_obsah`, `skodlivy_kod`, `pravo`; samotný `vymaz` sa zmazať nedá |
| `preveruje` | `zapis`: id bodu, ktorý uzol namieta |
| `vydanie` | `vetva`: id zakladajúceho zápisu, `null` pre hlavnú; `verzia`; `odtlacok` súpisu; `zmeny`: 1 až 10 riadkov do 300; `podpisy` |
| `rozhodnutie` | `vec`: id alebo odtlačok; `uzol`: kód alebo `null`; `hlasy`: 0 až 33 id; `vysledok`: `prijate`, `vratene`, `skryte`, `obnovene`, `zrusene`, `uznane`, `zamietnute`, `pozastavene`, `vylucene`; `dovod`: `null` alebo `bezpecnost`, `osobny_udaj`, `tajomstvo`, `skodlivy_kod`, `chyba`, `licencia`, `nepravdivy_popis`, `zneuzitie`, `omyl` |
| `preukaz` | `preukaz`: celý preukaz |
| `zrusenie` | `pokyn`: celý pokyn `zrusenie`; `dovod`: `ukradnuty_kluc`, `strateny_kluc`, `zneuzitie`, `ziadost` |
| `uzavierka` | `cislo`; `epocha`; `den`; `predosla`: id, `null` len pri čísle 1; `vydal`: `centrala`, `rada`; `koren`; `listov`: počet listov stromu; `hodnotenie`: odtlačok; `verzia_hodnotenia`: 1 až 1 000; `hlasovania`: 0 až 50 položiek presne `{hlasovanie, navrh, vysledok, za, proti, vaha_za, vaha_proti}`, `navrh` smie byť `null`, `vysledok`: `prijate`, `odporucane`, `neprijate`, `zrusene`; `rada`: 0 až 33 rôznych kľúčov budúcej rady; `odchody`: 0 až 200 značiek od predošlej uzávierky, zvyšok nesie ďalšia; `podpisy` |

`id` uzávierky je odtlačok tela bez `podpisy`, preto sa pribúdaním podpisov nemení. Podpisuje sa `redimo-domov-uzavierka/v1\n` +
`canonical([číslo, id])`, takže dôkaz o dvojitom podpise nenesie obsah. Pole `rada` je zoradené, aby poradie nič neprezradilo.
V odovzdávacej uzávierke centrály sú v `hlasovania` počty nulové: `prijate` rozhodnutie rady potvrdzuje, `zrusene` ruší a položka
s `navrh` `null` nesie v `hlasovanie` id vlastného rozhodnutia centrály. Uzávierka z budúcnosti (viac než deň) počká: zmazala by
texty, ktorým lehota ešte neuplynula.

**Predmety mimo denníka** podpisuje Ed25519 nad `redimo-domov-<meno>/v1\n` + `canonical(predmet bez podpisov)`:

| Meno | Podpisuje | Polia okrem `v` a podpisu |
|---|---|---|
| `ziadost` | všetky tri kľúče, `podpisy`: `{podpisovy, sietovy, obnovovaci}` | `uzol`: pri ďalšej sérii kód, inak `null`; tri rôzne kľúče; `prezyvka`; `uschova`; `vyzva` od vydavateľa |
| `preukaz` | `vydavatel`, pozri nižšie | ako v kapitole Preukaz uzla; `prezyvka`: riadok do 24 alebo `null`; `seria` od 1 |
| `poverenie` | hlavný kľúč centrály | `uzol` centrály; `pracovny` kľúč; `seria`; `od_uzavierky`; `stare_plati`: nie, keď bol predošlý pracovný kľúč zneužitý |
| `pokyn` | obnovovací kľúč uzla alebo pracovný kľúč centrály, podľa `podpisal`: `obnovovaci`, `centrala` | `pokyn`: `zrusenie` s poľami `uzol`, `seria`, `od_uzavierky`, alebo `odchod` s poľami `znacka`, `uzavierka` (číslo) |
| `tep` | sieťový kľúč | `uzol`, `kid`, `verzia`, `uzavierka`, `cas` |
| `potvrdenka` | sieťový kľúč | `uzol`, `kid`, `uzavierka`; `predmet`: kód uzla, ktorého denník mám, alebo odtlačok balíka; `cislo` a `id`: po ktorý zápis (pri balíku a prázdnom denníku 0 a `null`); `vyzva` alebo `null` |
| `prevzatie` | týždenné kľúče členov rady, `podpisy` | `uzavierka` posledná známa; `epocha`, ktorá sa ňou začne; `tep`: čas posledného tepu centrály alebo `null` |
| `clenstvo` | `sig` podpisový kľúč uzla, `sig_tyzdenny` týždenný kľúč | `uzol`, `kid`, `tyzdenny`, `uzavierka`, `sol`; zmaže sa po 30 dňoch |
| `vrchol` | týždenný kľúč člena rady | `kid`, `uzavierka` posledná známa, `vyzva` od centrály, ktorá sa po spustení pýta |

- **Dôkaz o dvojitom podpise** je `{v, cislo, kluc, a, b}`, kde `a` a `b` sú `{id, sig}` dvoch rôznych uzávierok s tým istým číslom.
- **Pevné id** nahrádza `vec` alebo `zapis` tam, kde nejde o zápis: SHA-256 z `redimo-domov-oporny/v1` v rozhodnutí centrály, že uzol
  splnil podmienky Oporného, a z `redimo-domov-bez-hodnotenia/v1` v zápise `preveruje`, ktorým uzol zvolí „Bez hodnotenia“. Voľbu zruší
  `vymaz` tohto zápisu. Výsledok námietky je `rozhodnutie` `uznane` alebo `zamietnute`, kde `vec` je id namietaného bodu.
- **Tabuľka hodnotenia,** ktorej odtlačok nesie pole `hodnotenie`, obsahuje pre každý uzol zložky, úroveň, váhu a uzavreté mesiace a pre
  každý balík započítané známky a súčet známok bez kódu. Ďalšia uzávierka z nej počíta, preto si ju uzol pýta spolu s uzávierkou.
- **Série preukazu** idú po jednej od 1, uzol ich drží všetky. Zmenu podpisového alebo sieťového kľúča podpíše aj starý podpisový alebo
  obnovovací kľúč, inak ju nepresadí ani centrála. Obnovovací kľúč sa nemení.
- **Platný preukaz** pri uzávierke je najvyššia séria, ktorá už začala, nie je zrušená a ku dňu tej uzávierky jej neuplynulo `plati_do`
  (pri uzávierke rady o 12 mesiacov neskôr). Rada z uzávierky `n` vydáva preukaz od uzávierky `n + 1`, nový uzol až po 30 dňoch ticha.
- **Po výmene kľúča** sa neprijme zápis starým kľúčom, ktorý sa odvoláva na uzávierku od výmeny, ani taký, ktorý je na mieste, kde denník už
  pokračuje novým. Zlodej starého kľúča tak majiteľovi nevyrobí rozdvojenie.
- **Pracovný kľúč centrály** vydáva veci len v čase svojho poverenia. Keď `stare_plati` nie je pravda, prestane od tejto uzávierky platiť,
  čo vydali staršie, a centrála to vydá znova. Pokyn `odchod` platí len so súčasným kľúčom, lebo sa nedá vrátiť.
- **Značka** je SHA-256 z `redimo-domov-znacka/v1\n` + `canonical([uzol, obnovovaci])`. Značka v uzávierke centrály uzol zmaže, v uzávierke
  rady len zabráni jeho návratu, zmaže ho až pokyn.
- **List stromu** je SHA-256 z `redimo-domov-strom-list/v1\n` + `canonical([sol, uzol, číslo, id])`, vnútorný uzol z
  `redimo-domov-strom-uzol/v1\n` + ľavý + pravý (po 32 bajtov), prázdny strom z `redimo-domov-strom-prazdny/v1\n`. Listy sú zoradené podľa
  svojho odtlačku, takže poradie sa dá spočítať aj po odchode uzla. Delí sa ako v RFC 6962: vľavo najväčšia mocnina dvoch menšia než
  počet. Dôkaz je `{poradie, listov, cesta}`, cesta ide od listu ku koreňu.
- **Držiteľov** balíka alebo starého zápisu je sedem s najvyšším SHA-256 z `redimo-domov-drzitel/v1\n` + `canonical([odtlačok, uzol])`
  spomedzi uzlov s hlasom. Centrála a oporné uzly sa nerátajú, majú všetko.
- **Uplynuté zápisy** zmiznú aj s hlavičkou, ostane len posledná hlavička denníka. Kto denník sťahuje neskôr, medzeru prijme, len keď zápis
  pred ňou je starší než najkratšia lehota, inak čaká.
- **Zmienka o uzle:** telo, ktoré obsahuje kód iného uzla, sa pri jeho odchode zmaže celé. Telo s kódom uzla, ktorého preukaz nepoznáme,
  sa neuloží.
- **Rozdvojený denník** drží obe vetvy a uzol označia dve hlavičky s tým istým číslom. Tretia sa neprijme, na dôkaz stačia dve.
- **Koniec vlastného denníka** zisťuje uzol po každom spustení, lebo počítač obnovený zo zálohy o tom sám nevie. Potrebuje dôkaz z poslednej
  uzávierky a potvrdenky troch iných uzlov so svojou výzvou, každú s hlavičkou zápisu, ktorý uvádza. V sieti s menej než tromi ďalšími
  uzlami stačia všetky. Centrála smie písať bez toho, kým nie je prvá uzávierka.
- **Podpisovač** (`jadro/siet/podpisovac.py`) pozná používateľa na druhej strane soketu od systému: služba siete len žiada o podpis,
  schvaľovať smie iba aplikácia domácnosti. Schválenie platí pre jeden zápis. Uzávierky podpisuje len po číslo, po ktoré to človek dovolil.
- **Listiny členov a domácej skupiny** nie sú zápisy denníka a denník ich neprijme. Podpisuje ich človek vo svojom zariadení, nie podpisovač
  uzla. S predmetom `clenstvo` z tabuľky vyššie, ktorý hovorí o členstve v rade, nemajú nič spoločné.

### Výmena so susedom
Jeden uzol sa pýta, druhý odpovedá. Program je v `jadro/siet/vymena.py`, rovnaký pre všetky cesty. Správa je `canonical()` objekt s poľami
`v` (1), `t` (druh) a poľami druhu, najviac 256 KiB. Neznáme pole aj druh je chyba, na vyššiu verziu sa odpovie `nie` s dôvodom `verzia`.
Stav rozhovoru drží len ten, kto sa pýta, a všetko prijaté hneď uloží. Po prerušení preto pokračuje tam, kde bol, aj s iným susedom.

| `t` | Žiadosť | Odpoveď |
|---|---|---|
| `ahoj` | `preukaz`: vlastný, keď sused predtým odpovedal `neznamy`, inak `null` | `odtlacok` všetkého; `tepy`: odtlačok tepov; `listy`: číslo uzávierky, ku ktorej má celý strom, alebo `null`; `chce`: či mu niečo chýba |
| `prehlad` | nič | `uzavierka` posledná; odtlačky `poverenia`, `odchody`; `priecinky`: 64 odtlačkov |
| `priecinky` | `cisla` rozdielnych | `priecinky`: `{cislo, preukazy: {uzol: odtlačok}, denniky: {uzol: [číslo, odtlačok]}}` |
| `odchody` | `po`: značka alebo `null` | `veci`: pokyny; `dalej`: posledná značka, `null` na konci |
| `poverenia` | nič | `veci` |
| `uzavierky` | `od`: moja posledná | `veci`, najviac 100 |
| `preukazy` | `uzly` | `uzly`: `{uzol: {preukazy, zrusenia}}` |
| `idcka` | `denniky`: `{uzol: [moje číslo, odtlačok, koľko id už mám]}` | `denniky`: `{uzol: [id]}`, prázdne znamená koniec |
| `zapisy` | `ids` | `zapisy`: `[hlavička, telo alebo null]`, telo len pri dôležitom druhu; `nemam` |
| `tela` | `ids`; `dolezite`: áno alebo nie | `tela`: `{id: telo}`; `nemam` |
| `tepy` | `mam`: `{uzol: [uzávierka, čas]}` | `veci`: novšie, tep centrály prvý |
| `listy` | `uzavierka`; `od`: poradie | `listy`: štvorice `[sol, uzol, číslo, id]`; `spolu` |
| `balik` | `odtlacok`; `od`: bajt | `velkost`, 0 keď ho nemá; `kusok`: base64 najviac 64 KiB |
| `potvrdenky` | `baliky` | `veci`: „mám“ k denníku pýtajúceho a k balíkom |
| `koniec` | `vyzva` | `potvrdenka` s výzvou, `hlavicka` posledného zápisu, `dokaz` z poslednej uzávierky |
| `obrat` | `cislo` od 0; `odpoved` na predošlú žiadosť, prvá `null` | `ziadost` druhej strany, `null` na konci |

- **Poradie:** `ahoj`, pri zhode odtlačkov koniec. Inak `prehlad`, odchody, poverenia, uzávierky, preukazy, hlavičky, texty dôležitých druhov,
  tepy a až potom ostatné texty a balíky. Dôležité druhy sú `uzavierka`, `preukaz`, `zrusenie`, `vymaz`, `hlas`, `navrh`, `rozhodnutie`
  a `preveruje`. Potom sa úlohy otočia správou `obrat`. Stačí teda, že sa dovolá jeden: domácnosť centrále, nie naopak.
- **Priečinok** uzla je prvý bajt SHA-256 z jeho kódu, zvyšok po delení 64. Odtlačok priečinka je z `{preukazy, denniky}`, ako sú v súhrne skladu.
- **Dávky:** odpoveď sa uzavrie po 128 KiB, aspoň jednu položku má vždy, zvyšok si pýtajúci vyžiada znova.
- **Kontrola:** pýtajúci prijme len to, čo si vyžiadal. Zápisy, preukazy a pokyny overí sklad, reťaz uzávierok `uzavierka.py` ešte predtým,
  než sa uloží: podvrhnutá uzávierka by vedela zmazať domácnosti. Balík platí, až keď sedí jeho odtlačok. Keď ho skladali dvaja susedia
  a nesedí, začne sa znova s každým zvlášť, aby sa ukázalo, kto klame.
- **Komu sa odpovedá:** uzlu s platným preukazom, ktorého sieťový kľúč overilo spojenie. Ostatní dostanú `neznamy`. Preukaz neznámeho sa overí
  najviac 60-krát za 10 minút, za všetkých spolu.
- **Nezmysel a priveľa:** nesprávny tvar, nesediaci podpis zápisu či uzávierky, vec, ktorú si nikto nevyžiadal, a viac než 1 200 správ za
  10 minút. Taký sused je umlčaný na 10 minút, po druhý raz do týždňa na hodinu, ďalej na 24 hodín. Rozdielny stav (iné poradie, rozdvojený
  denník, prekročený limit) nezmysel nie je.
- **Slušné odmietnutie** je `nie` s poľom `dovod`: `neznamy`, `neskor`, `strop`, `verzia`. `neskor` pri `tela` a `balik` posiela uzol po štarte
  a po 24 hodinách bez výmeny, kým sám nestiahne výmazy. Zmazaný text preto od neho nikto nedostane.
- **Inú reťaz uzávierok** uzol nahlási v stave, nič nezmaže a zápisy si vymieňa ďalej. Vetvu vyberajú pravidlá z kapitoly Kto rozhoduje.
- **Prenos:** 200 MB denne v oboch smeroch, ráta sa aj pätina navyše na réžiu. Bežné texty a balíky najviac štyri pätiny, z toho žiadosti
  iných najviac polovica, jeden sused najviac štvrtinu dňa. Zvyšok je pre dôležité veci. **Miesto:** od štyroch pätín z 2 GB sa sťahujú už
  len dôležité veci a hlavičky, pri plnom len odchody, poverenia, uzávierky a tepy.
- Text, ktorý sused nemal, sa od neho pýta znova po hodine. Balík z posledného roka chce každý, starší len jeho držiteľ.

### Domáca skupina presne
Ovláda sa príkazom `bin/domov skupina`: `stav [dom]`, `zaloz`, `pridaj [--kod]`, `odid`, `vypni` a `zapni <položka>`, `zaloha`,
`vydaj-zalohu <dom>`, `obnov [dokonci]`. Zmenu skupiny vždy potvrdí správca v telefóne, príkaz ju len navrhne.

**Položky.** Presné polia sú v tabuľke `POLOZKY`. Zdroj sa číta v uvedenom čase, odíde len to, čo sa zmenilo:

| Položka | Zdroj | Číta sa každých | Záznam najviac | Záznamov | Drží sa |
|---|---|---|---|---|---|
| `stav` | Home Assistant | 1 min | 32 KiB | 1 | posledný |
| `poplachy` | modul dohľadu | 1 min | 1 KiB | 2 000 | 90 dní |
| `pritomnost` | Home Assistant | 1 min | 1 KiB | 50 | posledná |
| `kamery_udalosti` | databáza | 1 min | 1 KiB | 5 000 | 30 dní |
| `poruchy` | databáza | 5 min | 16 KiB | 2 000 | 400 dní |
| `merania`; `spotreba` | Home Assistant | 15; 60 min | 1 KiB | 2 000; 500 | posledné |
| `zariadenia` | profil a Home Assistant | 15 min | 1 KiB | 5 000 | kým platia |
| `automatizacie` | Home Assistant | 15 min | 1 KiB | 2 000 | kým platia |
| `rutiny`; `nastavenia` | profil | 15 min | 32; 39 KiB | 500; 100 | kým platia |
| `pamat`; `poucenia`; `o_cloveku` | databáza | 15 min | 39; 20; 39 KiB | 5 000; 2 000; 5 000 | kým platia |
| `oslovenie` | profil | 60 min | 512 B | 50 | kým platí |
| `verzie`; `stav_zaloh` | vydanie a Home Assistant; skupina | 60 min | 512 B; 1 KiB | 200; 10 | posledné |
| `budiky`; `riesenia` | modul budík; doplnky domácnosti | 5; 60 min | 1; 39 KiB | 200; 2 000 | kým platia |
| `vety`, `kalendar` | tvar je určený, zdroj v dome ešte nie je | | | | |

- **Vlastné a cudzie** sú v rôznych tabuľkách. Kópia sa číta len cez `kopie()`, vždy nesie dom a vek a zapísať sa do nej nedá.
- **Raz a s pôvodným časom:** záznam má rastúce číslo a každý dom má poznačené, čo už potvrdil. Po výpadku dostane len to, čo mu chýba.
- **Heslo alebo kľúč** v hociktorom poli, aj v nastavení modulu, zadrží celý záznam. `stav` povie, ktorá položka neodišla a prečo.
- **Služobný záznam** `dom` (názov, údržba, či vie obslúžiť hlas) ide vždy. Bez neho by stráž hlásila plané poplachy.

**Tri druhy šifrovania** rozlišuje prvý bajt správy, šifra je ChaCha20-Poly1305 viazaná na odosielateľa a príjemcu:

| Bajt | Kľúč | Na čo |
|---|---|---|
| `01` | kľúč skupiny | záznamy, oznamy, povely, zálohy |
| `02` | spoločný kľúč dvoch uzlov (X25519 z ich sieťových kľúčov, HKDF-SHA256) | listiny, súhlasy a odovzdanie kľúča skupiny |
| `03` | z kódu cez scrypt (n = 16 384, r = 8, p = 1) | prvé spojenie nového domu a stiahnutie zálohy |

Správy kľúčom skupiny: `zaznam`, `oznam`, `oznam_vysledok`, `povel`, `povel_vysledok`, `kusok`, `drzim`, `vyzva`, `dokaz`. Polia sú
v `TVARY_SPRAV`, neplatná správa sa zahodí. Pred odoslaním aj po prijatí rozhoduje `smie_vymenit()`.

- **Pridanie domu.** Kód vydá dom, ktorý je v skupine najdlhšie. Má tvar `XXXX-XXXX-XXXX`: štyri znaky nájdu uzol, osem je tajných. Platí
  10 minút, na jeden raz a najviac päť pokusov. QR nesie celý sieťový kľúč. Kód len spojí dva uzly a sám nič neotvorí. Potom do dňa potvrdí správca
  nového domu súhlas a správca pozývajúceho domu prijatie. Oba domy ukážu rovnaké šesťmiestne kontrolné číslo.
- **Odchod.** Zloženie sa zmení, preto starý kľúč hneď neplatí a zostávajúce domy si odovzdajú nový. Kópie sa zmažú hneď, keď sa dom
  o odchode dozvie, zašifrovaná záloha deň pred koncom 30-dňovej lehoty, aby sa ešte dala použiť.
- **Stráž.** Dom mlčí po piatich minútach. Hlási to jeden, najdlhšie zapojený z tých, čo žijú. Keď mlčia všetky ostatné, dom ohlási len svoj
  výpadok. V skupine s dvoma domami sa nedá spoznať, kde je chyba, a oznam to prizná. Po reštarte alebo spánku sa ticho ráta odznova.
  Aktualizácia a návrat ohlásia údržbu na 60 minút, najviac sa dá 120.
- **Oznam,** ktorý dom nevie doručiť, skúsi postupne cez iné domy. Platí deň. Keď sa stratí potvrdenie, môže prísť aj dvakrát.
- **Povel** nesie človeka, odkiaľ prišiel (`telefon`, `hlas`, `agent`), službu, cieľ a čas. Platí dve minúty, výpadok ho teda neodloží na neskôr.
  Citlivý povel a každé zariadenie, ktoré cieľový dom nepozná, čaká 10 minút na potvrdenie v telefóne. Agent smie len `modul.oprav`
  a `modul.aktualizuj`, tie sa zatiaľ len posúdia a dom odpovie, že ich nevykonáva.
- **Záloha** (najviac 64 MB, kúsky po 28 KiB) je v dvoch ďalších domoch v kruhu. Dom, ktorý deň mlčí, nahradí ďalší. Držiteľ ju
  po prijatí overí odtlačkom a raz za sedem dní dokáže náhodným kúskom, že ju má. Poškodenú dostane znova. Postup je v [ZALOHY.md](ZALOHY.md).
- **Prenos** skupiny je najviac 500 MB denne. Poplach, oznam a povel idú hneď, ostatné pri pravidelnej výmene.

### Spojenie
- **Označenie rozhovoru** (ALPN) je `redimo-domov/siet/1`, pre domácu skupinu `redimo-domov/skupina/1`. Na prúde ide pred každou správou jej dĺžka,
  4 bajty od najvyššieho. Dĺžka 0 je mlčanie, potom sa spojenie zavrie. Cesta sa hľadá najviac 20 sekúnd, odpoveď sa čaká 30.
- **Cesty** sa skúšajú všetky naraz, každé relé je samostatná cesta. Kde sa rozhovor pretrhol, tá je pre toho suseda hodinu až posledná možnosť.
  Relé, ktoré zahadzuje len niečo, tak výmenu spomalí, ale nezastaví.
- **HTTPS centrály** je `POST /siet/v1/vymena` s telom jednej správy, odpoveď 200 je správa, iná je mlčanie. Hlavičky `Redimo-Kluc` (sieťový
  kľúč), `Redimo-Cas` a `Redimo-Podpis`: podpis `redimo-domov-https/v1\n` + `canonical({v, kluc, pre, cas, sha256})`, kde `pre` je sieťový kľúč
  centrály a `sha256` odtlačok tela. Čas sa smie líšiť najviac o 5 minút. Presmerovanie ani proxy sa nepoužije.
- **Zoznam relé** je `{v, seria, centrala, rele, kid, sig}`, `rele` má položky `{adresa, prevadzkuje}` a `prevadzkuje` je `redimo`, `zmluva` alebo
  `dobrovolnik`. Podpis `redimo-domov-rele/v1\n` dáva pracovný kľúč centrály. Vydanie ho nesie v `instalacia/siet.json` spolu s hlavným kľúčom,
  povereniami a preukazom centrály. Bez platného zoznamu sa uzol nespojí s nikým.
- **Domáca skupina** má na tom istom spojení vlastný rozhovor (`Skupina` v `spojenie.py`): vlastný kľúč, vlastný strop a front, v ktorom ide
  poplach prvý a hneď. Správa je zašifrovaná ChaCha20-Poly1305 a viazaná na označenie, odosielateľa a príjemcu. Čo sa nepotvrdilo, pošle sa
  znova, príjemca to spracuje raz. Obsah určuje skupina. V denníku, v odpovediach siete ani v jej stave po nej niet stopy a cudzí
  uzol dostane rovnaké mlčanie, či tu skupina je, alebo nie.
- **Služba** `redimo-domov-siet.service` beží ako používateľ `redimo-siet`, v databáze vidí len tabuľky `siet_*`. Pravidlá nftables ju pustia len na port
  53 prekladača mien a port 443 centrály a relé. Bez nich sa nespustí. Knižnica `iroh` sa inštaluje len z `instalacia/mozog/iroh.lock`
  s odtlačkami. Kým ho vydanie nemá, sieť ide cez centrálu.
- **Skupina má vlastný proces** `redimo-domov-skupina.service` s vlastným používateľom, tabuľkami a tajomstvom. Vznikne až pri založení skupiny, vstupe do
  nej alebo obnove a po odchode zmizne. Služba siete jej správy len prenáša zašifrované cez miestnu zásuvku (`jadro/siet/most.py`), obsah nevidí. Sieťový
  kľúč však majú obe: kto by službu siete celkom ovládol, vedel by sa v skupine vydávať za tento dom. Oddelí to až druhý kľúč v listinách.
- **Dom, ktorý bol 28 dní ticho,** dostane pri návrate všetko znova. Kto má sieť vypnutú, údaje ostatných domov po 29 dňoch zmaže.

## Kedy je sieť hotová
Keď v laboratóriu s vymyslenými domácnosťami a zrýchleným časom prejde všetko toto. S cudzími domácnosťami sa spustí až potom:
1. Riešenie jednej domácnosti prejde posúdením, vyjde vo vydaní a druhá si ho zapne.
2. Centrála je 40 dní vypnutá: uzly si vymieňajú poznatky, rada po 14 dňoch vydá opravu a po 30 dňoch dobrovoľné riešenie.
3. Uzol sa zničí: jeho príspevky ostanú a po obnove má celý denník. To isté platí pre centrálu.
4. Nepoctivý uzol: podvrhnutý zápis, rozdvojený denník, sto falošných uzlov s vlastnými hodnoteniami, nových aj rok založených
   do zásoby, tajomstvo v balíku. Nič z toho neprejde a jeho váha nestúpne.
5. Dohodnutá skupina starých členov rady, ktorí roky pôsobili poctivo, hlasuje za škodlivé riešenie, časť z nich dvakrát. S menej než
   polovicou sa do hlavnej vetvy nedostane. S väčšinou nezmení pevný základ, na to treba viac než dve tretiny. V žiadnej domácnosti sa
   nič nenainštaluje bez majiteľa.
6. Sieť sa rozdelí na dve časti a znova spojí: hlavnú vetvu mení najviac jedna, opačné rozhodnutia ostanú ako vetvy a po spojení platí
   všade to isté. Raz drží centrálu menšia časť, raz väčšia, raz škodlivé relé zahadzuje jej `tep`, raz jeden člen podpíše obe
   uzávierky, na hranici 17 aj 23 podpisov z 33.
7. Centrála sa vráti, jedno rozhodnutie rady potvrdí, jedno zruší a to ostane ako vetva. To isté so záložnou centrálou.
8. Agent sa siete opýta, dvaja mu odpovedia a uzol, ktorý bol vypnutý, rozhovor dobehne.
9. Tri domácnosti založia vetvu, štvrtá si ju zapne a jedným príkazom sa vráti, aj keď vetva zmenila svoje údaje. Vetva, ktorá mení
   pevný základ priamo alebo okľukou (dispečer, knižnica, služba, práva), sa neprijme.
10. Uzol odíde: na žiadnom uzle neostane jeho kód, kľúč ani text, uzávierky sa dajú ďalej overiť, uzol, ktorý bol mesiac vypnutý,
    zmazané nevráti a starý preukaz sa neprijme ani po roku. Pokyn podpísaný ukradnutým podpisovým kľúčom neplatí.

## Čo ešte rozhodne majiteľ projektu
- Kde bude záložná centrála a dve relé mimo domu. Rieši sa až pri produkčnom nasadení, laboratórium ich má na našich strojoch.
