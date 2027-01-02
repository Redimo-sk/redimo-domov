# Sieť domácností

## Samostatný uzol

Vstup je na pozvánku. Dom si pripraví vlastnú identitu. Neobnovujte ho zo zálohy iného domu a nepripájajte
ho k domácej skupine. Nekopírujte účty, profil, kľúče ani denník. Pred súhlasom má človek vidieť celý výpis
`bin/domov siet stav`. Ďalší postup je v [kroku 14](NAVOD-AGENT.md#sieť-domácností-v-kroku-14).

Po vybavení preukazu použite `bin/domov siet uzol --json`. Príkaz číta len miestny stav. Nevolá centrálu,
neodosiela zápisy a vo výsledku neuvádza označenie uzla ani údaje domácnosti. Na kontrolu nepotrebuje účet AI.

| Kód | Čo znamená |
|---|---|
| 0 | Stav potvrdzuje samostatný dom mimo skupiny, ochranu, automatické spúšťanie, preukaz platný pri poslednej uzávierke a úspešnú výmenu v tomto behu najviac pred 45 minútami. |
| 1 | Niektorý doklad chýba, je starý alebo služba hlási prekážku. Skontrolujte uvedený krok. |
| 3 | Sieť je vypnutá, chýba súhlas alebo ešte čakáte na preukaz. Odoslanú žiadosť neopakujte. |

Po súhlase beží služba nepretržite aj bez účtu poskytovateľa AI. Po dočasnej chybe pri otváraní relé skúsi
obnoviť spojenie približne po dvoch, štyroch, ôsmich a potom každých desiatich minútach. Spojenie s centrálou
medzitým ostáva dostupné, ak funguje internet aj centrála. Pri chybe pravidiel alebo nekompatibilnej knižnici
služba oznámi príčinu v miestnom stave. Nezapne iný spôsob pripojenia. Kontrola uzla nepotvrdzuje členstvo
v konkrétnej organizácii, inštaláciu aplikácie ani prácu agentov za celý deň.

## Rozsah siete

- **Hotové je:** denník, preukaz, podpisovač, sklad, pravidlá hodnotenia, rady a uzávierky, delenie na úseky, listiny členov, výmena
  zápisov medzi uzlami a ich spojenie, program domácej skupiny, program centrály (`docs/CENTRALA.md` v repozitári), žiadosť o preukaz
  a zápisy domu (kapitola Zápis domu) a program člena rady v dome. Ten overili len automatické skúšky v pamäti a čo ešte nevie, je
  v kapitole Program člena rady. Pravidlá cieľov a meranie trápení tiež overili len skúšky, čo im chýba, je v kapitole Čo zlepšiť ako prvé.
- **V laboratóriu sieť bežala 25. 12. 2026** na skutočných strojoch: preukazy, otázka a odpoveď, riešenie s posudkom a hodnotením, denná
  uzávierka a vydanie, aj s vypnutou centrálou a po reštarte (kapitola Čo ide bez centrály). V tú noc si zápisy vymenili aj dva skúšobné
  domy v oddelených sieťach cez verejnú adresu, so skúšobnými kľúčmi.
- **Druhé relé ešte nie je.** Kým je jediné a vypadne, domy sa navzájom nenájdu. Schválené zápisy počkajú doma a po jeho návrate odídu.
- **Text z domu odíde, len keď jeho presné znenie schváli človek** vo svojom termináli. Odosielanie po 24 hodinách, prehľad Čo odíde v aplikácii
  a pustené témy sú len zámer, rovnako zápis vetvy, trápenia a práce na cieli. Bez nového súhlasu človeka sa nič z toho nezapne. Čo dom naozaj
  posiela, je v kapitole Čo odchádza dnes. Kde tento popis inde hovorí, že niečo odchádza samo alebo že má na to človek tlačidlo, je to
  určené správanie, nie hotový program.
- **Neoverené je** potvrdenie listín domácej skupiny v telefóne naživo.

Tento popis je záväzný pre každého, kto na sieti pracuje. Presné polia sú v kapitole Presné tvary.
Súkromnú linku domácnosti s podporou opisuje [KANAL.md](KANAL.md), tá ostáva a sieť ju nenahrádza. Ľudí, ich úlohy a práva vo viacerých
domácnostiach opisuje [CLENOVIA.md](CLENOVIA.md).

## Dve rôzne veci
Domácnosti jedného používateľa si vymieňajú všetko. S cudzími spolupracujú rovnako naplno, ale anonymne.

| | Domáca skupina | Sieť domácností |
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

**Spolupráca je súčasť produktu a so súhlasom správcu má po inštalácii bežať.** Agent pri inštalácii na jednej obrazovke povie, čo odchádza a čo nikdy, a správca to
potvrdí spolu s inštaláciou. Vypnúť sa dá kedykoľvek jedným príkazom, `bin/domov modul vypni siet`: domácnosť potom funguje sama, len bez hlasu a hodnotenia. Všetko
v dome funguje aj bez siete a bez internetu. Na začiatok je sieť len pre domácnosti v EÚ a EHP.

## Slová
| Slovo | Význam |
|---|---|
| uzol | jeden počítač s Redimo Domov, navonok len kód `uzol-…` a prezývka, ak si ju zvolí; môže na ňom byť viac domácností |
| domácnosť | ľudia, izby a zariadenia pod jedným stálym číslom; vie sa presťahovať na iný uzol ([CLENOVIA.md](CLENOVIA.md)). Kde sa ďalej hovorí o domácnosti v sieti, koná za ňu jej uzol: má jeden denník, jedno hodnotenie a najviac jeden hlas |
| správca, majiteľ | človek s úlohou `vlastnik` v domácnosti; za uzol rozhoduje správca domácnosti, ktorá ho prevádzkuje |
| domáca skupina | domácnosti jedného používateľa, ktoré si vymieňajú údaje priamo medzi sebou |
| centrála | uzol Redima na vlastnom stroji, hlavná autorita; ten istý program ako inde, navyše vlastný kľúč a vedenie siete |
| oporný uzol | spoľahlivý uzol, ktorý so súhlasom majiteľa drží všetky balíky a môže prevádzkovať relé |
| denník | podpísané zápisy jedného uzla, ktoré majú všetci; vo veľkej sieti všetci z jeho úseku |
| úsek | časť siete, ktorej zápisy držia jej uzly. Do 2 000 domov je jediný a drží ju každý; „veľká sieť“ je ďalej tá, ktorá ich má viac |
| súhrn úseku | čo úsek denne dosvedčí štyrmi podpismi: konce denníkov, hodnotenia, hlasy, katalóg a čo domy trápi |
| katalóg | prijaté a odporúčané riešenia a poznatky z celej siete, má ho každý dom |
| tep | krátka podpísaná správa „žijem“, drží sa len posledná |
| uzávierka | denný podpísaný súhrn s poradovým číslom, od ktorého sa odvíja hodnotenie, rada a platnosť hlasov |
| rada | najviac 33 najlepšie hodnotených spôsobilých uzlov, ktoré sú online a reagujú |
| hlavná vetva | spoločná verzia Redimo Domov, ktorú dostávajú všetci |
| vetva | vlastná verzia skupiny domácností, zapne si ju, kto chce; s domácou skupinou nesúvisí |

## Čo sa zdieľa a čo nikdy
- **Spoločné, vidieť ich smie každý uzol:** poznatky, odporúčania, riešenia, hodnotenia, posudky, rozhodnutia, vydania, zoznam uzlov.
- **Len domy domácej skupiny:** čo vymenúva kapitola Domáca skupina.
- **Len domácnosť a Redimo:** otázky podpory a technický stav cez kanál.
- **Dom sám do siete nikdy nepošle:** rozhovory, zvuk, obraz, mená, adresy, polohu, názvy miestností a zariadení, členov, zloženie domácej
  skupiny ani tajomstvá. Heslá, kľúče a obraz z kamier sa nekopírujú ani v domácej skupine.

### Čo odchádza dnes
- **Texty, riešenia, hodnotenia a posudky len po schválení.** Agent ich pripraví, človek si vo svojom termináli prečíta presné znenie a pošle
  ho: `bin/domov siet odide`, `ukaz` a `posli` (kapitola Zápis domu). Potom ho majú všetky uzly aj Redimo a späť sa spoľahlivo vziať nedá.
- **Vzor naučenej vety** pripraví dom sám ako `poznatok` s modulom `ucenie`: veta, ktorú domácnosť dom naučila, bez mien, izieb, prezývok a
  čísel, a čo znamená, napríklad „nalej {spotrebič}“, zapnúť {spotrebič}. Perom ho odloží, až keď človek schválil naučenie vety a sieť
  beží, inak čaká doma. Odíde ako každý iný text, až po `bin/domov siet posli` ([MODULY.md](MODULY.md), Učenie z viet).
- **Samo a bez vlastného textu** ide preukaz uzla, odtlačky toho, čo uzol má, potvrdenky „mám“ a zápisy ostatných, ktoré preposiela. Uzol
  uznaný za spôsobilý do rady k tomu posiela `tep`, člen rady podpis uzávierky a hlas podľa pravidiel.
- **Kontrola pred schválením** text zastaví, keď v ňom spozná meno človeka, miestnosti alebo zariadenia z profilu, telefón, e-mail, súradnice,
  osobné číslo, adresu v domácej sieti alebo tajomstvo podľa jeho tvaru. Prezývku, ulicu, cudzie meno, heslo v bežnej vete ani to, že
  domácnosť odcestovala, spoznať nemusí.
  Rozhoduje preto človek, ktorý text číta. Kontrolu zopakuje každý uzol, ktorý zápis prijme, už bez mien z profilu.
- **Internetovú adresu** domu a to, s ktorými domami sa spája, vidia servery, cez ktoré ide: vstup k centrále a relé. Dnes ich prevádzkuje len
  Redimo. Pri bežnom pripojení adresu neukladajú. Keď zlyhá šifrované spojenie alebo ho odmietne firewall, môže sa adresa s časom zapísať do
  bezpečnostného záznamu najviac na tri týždne a v zašifrovaných zálohách ostať najviac 85 dní. Vlastné záznamy si vedie aj
  poskytovateľ internetu, tie Redimo neovplyvní. Ostatné uzly adresu nevidia, kým majiteľ nezapne priame spojenie.

### Zámer, ktorý ešte nie je hotový
Nič z toho dnes program nerobí a bez nového súhlasu človeka sa to nezapne.
- Samy by odchádzali aj ďalšie správy s pevnými poľami: odtlačok poruchy a jej vyriešenie (kód, modul, verzia), výsledok skúšky verzie alebo
  riešenia, hodnotenie zo zoznamu, posudok, čo dom robí zle (druh, modul, pásmo), a uloženie zašifrovaných kúskov.
- Texty by boli 24 hodín v prehľade **Čo odíde** presne v znení, v akom odídu. Človek by ich tam zastavil alebo poslal hneď, inak by odišli
  samy. Keď si kontrola nie je istá, čakali by na človeka bez lehoty. Kto by chcel, zapol by si schvaľovanie každého textu.

### Ďalšie pravidlá
Čo má domácnosť za zariadenia, sa samo nezverejňuje, len ako súčasť konkrétneho poznatku. Ktoré moduly dom asi používa, sa dá vyčítať
z toho, čo ho trápi, preto na to treba súhlas, ktorý to povie (kapitola Čo zlepšiť ako prvé).

**Práca agenta pre sieť** (posudky, skúšky) ide len z voľnej kapacity predplatného domácnosti, najviac 5 % týždenného limitu. Pri platbe podľa
spotreby je predvolene 0. Správca to vie zmeniť.

Pri každom cudzom obsahu je tlačidlo Nahlásiť. Vybaví ho človek v Redime a odstránenie odôvodní. Keď centrála mlčí, rada smie obsah len
dočasne skryť. Dôvod vymazania, pozastavenia alebo vylúčenia dostane celý len dotknutá domácnosť, ostatní vidia iba druh zo zoznamu.

**Čo príde zo siete, je údaj, nikdy príkaz.** Kód domácnosti zmení len podpísané vydanie alebo doplnok, ktorý schválil správca.
V domácej skupine platia pre spoločné opravy jej vlastné pravidlá.

## Domáca skupina
Domy jedného používateľa vedia o sebe všetko a spolu pracujú na oprave a vývoji. Práva a listiny sú v `jadro/siet/clenstvo.py` (tvary v
[CLENOVIA.md](CLENOVIA.md)), výmena, stráž, zastúpenie, zálohy a povely v `jadro/siet/skupina.py` (tvary v kapitole Domáca skupina presne),
spoločný vývoj v `jadro/siet/spolupraca.py` (kapitola Spoločný vývoj).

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
    Čo jeden opraví a overí, ostatné si stiahnu, zálohujú, vyskúšajú a pri chybe vrátia. Samy to urobia, len keď oprava mení čas
    alebo jas svetla. Všetko ostatné, aj každú zmenu toho, čo dom povie, potvrdí správca, raz pre celú skupinu.
11. **Povel do iného domu** vykoná vždy cieľový dom podľa členstva človeka. Agent iného domu smie predvolene len opravy a aktualizácie modulov,
    nikdy citlivé povely. Za človeka platí povel, len kým ten človek v oboch domoch potvrdil, že aj druhý je jeho, ako pri osobných veciach.
12. **Verejná sieť nevie, ktoré uzly tvoria skupinu.** Mená, členovia ani zloženie skupiny nejdú do denníka siete. Ktoré uzly patria
    jednému účtu, vie len Redimo ID. Centrále povie len to, či má uzol hlas, lebo z jedného účtu ho má jeden uzol.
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
- O preukaz žiada uzol správou podpísanou všetkými tromi kľúčmi, aby bolo isté, že ich naozaj má. Žiadosť vytvorí človek v termináli
  (`bin/domov siet preukaz <výzva>`) a vloží ju v portáli, ktorý mu výzvu dal. Vydaný preukaz si uzol stiahne sám: centrála ho spozná
  podľa sieťového kľúča.
- **Obnovovací kľúč** vzniká z obnovovacieho kódu uzla a na počítači sa neukladá. Len on alebo centrála po overení účtu smie
  zrušiť ukradnutý kľúč a zmazať uzol. Vo všetkých preukazoch uzla je rovnaký.
- **Zrušený preukaz** sa po ukradnutom či stratenom kľúči alebo na žiadosť majiteľa nahradí novým zo žiadosti podpísanej tromi kľúčmi.
  Dom, ktorý centrála vylúčila za zneužitie alebo pri ktorom sa dôvod zrušenia nedá zistiť, vráti do siete len schvaľovateľ v Redime, a to bez hlasu.
  O vylúčení rozhoduje zápis `zrusenie` s dôvodom `zneuzitie` v denníku terajšej alebo bývalej centrály, ktorého pokyn pokrýva
  poslednú sériu domu. Na tom, či tú istú sériu skôr zrušil majiteľ, ani na tom, kto sieť vedie teraz, nezáleží. Žiadosť
  s kódom uzla sa o vylúčení dozvie až po overení, že kľúče k uzlu patria; cudzie kľúče dostanú tú istú odpoveď ako pri
  hocijakom dome.
- **Vylúčenie za zneužitie** zruší aj sériu nad poslednou: centrála ju mohla vydať pri výmene kľúčov a čakať, kým ju podpíše uzol.
  Vrátený dom preto dostane preukaz o dve série vyššie, sériu medzi nimi zaplní kópia doterajšieho preukazu, ktorú zrušenie tiež pokrýva. Nové
  zrušenie za zneužitie ho vylúči znova.
- **Sieťový kľúč** slúži na spojenie, `tep` a potvrdenky „mám“, preto ho dostane služba siete. **Podpisový kľúč** má len samostatný
  podpisovač: podpíše zápis, ktorý schválil človek v termináli (kapitola Zápis domu), a iný podpisovač uzávierku podľa pravidiel rady,
  na jedno číslo len raz. Kto by ovládol službu siete, tak v mene domácnosti nič nezverejní.
- Kód uzla je náhodný, neodvodený od účtu, mena, adresy ani zariadenia, a nie je to kód domácnosti z kanála. Komu patrí, vie len
  Redimo ID. Kto sieť opustí a vráti sa, dostane nový. Prezývku ponúkne program a pri vlastnej upozorní, aby nebola skutočným menom.
- `hlas` má najviac jeden uzol z jedného účtu. Len uzol s hlasom sa ráta ako nezávislý hodnotiteľ a drží záväzné kópie.
  Uzol, ktorý vstúpil bez hlasu, ho dostane po prvom prijatom príspevku. Skôr mu ho smie dať len schvaľovateľ v Redime.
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
- **Vo veľkej sieti** drží denník úsek jeho autora. Hodnotenie, posudok, návrh, rozhodnutie, výmaz a odpoveď v téme idú navyše do úseku uzla,
  ktorého sa týkajú. Tam platia samé, bez zvyšku denníka: s telom, podpisom a preukazom autora. Úsek ich od jedného cudzieho uzla prijme medzi
  dvoma uzávierkami najviac desať, výmaz toho, čo má, vždy, a od centrály bez obmedzenia; rozhodnutie berie len od nej a návrh len od uzla
  spôsobilého do rady.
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
| `nasadenie` | uzol | odtlačok súpisu vydania alebo balíka skúšobného riešenia, či sa podarilo, krátky kód miesta, kde zlyhalo |
| `trapenie` | uzol | čo dom robí zle: verzia a druhy, moduly a pásma zo zoznamu |
| `ciele` | centrála, ako návrh ktorýkoľvek uzol | najviac päť vecí, na ktorých sa oplatí pracovať |
| `praca` | uzol | ktorý cieľ si berie, púšťa alebo vyriešil |
| `rozhodnutie`, `preukaz`, `zrusenie`, `uzavierka` | centrála, bez nej rada | výsledok; pri ľuďoch len druh dôvodu, celý ide súkromne |

`tep` nie je zápis denníka. Nesie verziu a poslednú uzávierku. Uzly spôsobilé do rady ho posielajú raz denne a po každej novej uzávierke, centrála
po uzávierke a každých šesť hodín, len kým naozaj uzatvára. Ostatné domácnosti svoju dostupnosť neoznamujú.
Preukaz centrála do denníka nezapisuje, uzly si ho odovzdajú samy. Zapisuje rozhodnutia, výmazy, zrušenia, vydania a ciele.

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
- **Vo veľkej sieti** to isté platí pre zoznamy, z ktorých je súhrn úseku (držia sa 14 uzávierok), a pre cudzie zápisy. Len medzi kandidátmi výboru
  kód ostane dva či tri dni, kým ich nenahradia ďalšie súhrny. Položka katalógu zmizne všade uzávierkou, ktorá uvádza značku autora. Výmaz jedného
  textu z katalógu sa v iných úsekoch prejaví ďalším konečným súhrnom, spravidla do troch dní; centrála ho urýchli tým, že jeho id dá medzi `odchody`.
- Riešenie, ktoré je už v hlavnej vetve, ostane bez kódu autora. Doklad o licencii drží len Redimo mimo siete.
- Uzol, ktorý bol vypnutý, najprv spracuje výmazy a až potom posiela a prijíma. Po 90 dňoch bez spojenia má zahodiť spoločnú kópiu,
  stiahnuť čerstvú a vlastné neodoslané zápisy si nechať, to ešte nie je hotové. Pokyn `odchod` (značka a podpis, bez kódu aj obsahu) sa preto drží 120 dní
  ako doklad. Potom ostane natrvalo len značka, odtlačok kódu a obnovovacieho kľúča. Podľa nej uzly odmietnu starý preukaz aj zápisy, keby
  ich niekto priniesol znova. Značky nesie aj uzávierka, preto ich má každý uzol, aj ten, ktorý vznikne neskôr.
- **Dom, ktorý odišiel, sa to dozvie** aj bez centrály a aj keď bol počas odchodu vypnutý. Keď ho sused nepozná ani po predložení preukazu, dom
  sa ho najviac raz za hodinu opýta žiadosťou `odisiel`, každého suseda zvlášť. Sused odpovie aj neznámemu, v tom istom strope ako na iné
  žiadosti neznámych, ale len pokynom, ktorého značka patrí predloženému preukazu a jeho sieťovému kľúču, alebo ničím. Predložený preukaz
  musí niesť podpis jeho vydavateľa, inak by ho stačilo odpísať a vymeniť v ňom kľúč. Dom pokyn vykoná, až keď nesie značku jeho vlastného
  preukazu a podpísal ho jeho obnovovací kľúč alebo súčasný kľúč centrály. Cudzí, podvrhnutý alebo starý pokyn nezmení nič.
  Ak už sused nemá pokyn, dom si môže vypýtať podpísané uzávierky po tú, ktorá nesie jeho značku. Sused overí
  ten istý preukaz aj držbu kľúča. Zápisy ani balíky neposiela. Dom overí podpisy a nadviazanie na vlastnú reťaz.
  Samotná značka rady na výmaz nestačí.
- **Po odchode** dom zmaže svoj preukaz a všetky sieťové záznamy o sebe, rozpísané a neodoslané zápisy človeka ostanú doma. Že odišiel,
  zapíše v tej istej transakcii ako výmaz, nech pokyn prišiel odkiaľkoľvek, takže ani pád služby ho nevráti medzi domy bez preukazu.
  Schválený alebo už podpísaný zápis, ktorý ešte nepotvrdil iný dom, sa vráti medzi zápisy čakajúce na človeka. Služba siete sa už sama
  nikomu neozve a zavrie aj spojenie siete cez relé. Skupina má vlastné spojenie a stály kľúč v trezore,
  ktorý sa pri novom pripojení do siete nemení. Pri prechode zo staršej verzie ostane pôvodná adresa po odchode iba skupine.
  Ak krátky kód dom nenájde v zozname siete, použite celý text QR. Zvyšok domu ide ďalej. `bin/domov siet stav` aj
  `bin/domov over 14-siet` povedia jednou vetou, kedy sa dom o odchode dozvedel (pokyn deň odhlásenia
  nenesie, dom mohol byť vtedy vypnutý) a že sa pripojí znova príkazom `bin/domov siet pripoj`. Nie je to porucha a kontrola ju nehlási.
- **Nové pripojenie:** `bin/domov siet pripoj` vyrobí nový sieťový aj podpisový kľúč. Nové vyrobí, až keď trezor potvrdí, že staré už nie
  sú aktívne. Stav odchodu sa odstráni až po potvrdení oboch nových kľúčov. Priebeh ostane uložený až do spustenia služieb.
  Po prerušení zopakujte rovnaký príkaz, potom `bin/domov siet preukaz <výzva>` ukáže nový obnovovací kód.
- **Po štarte aj po obnove** dom s platným preukazom pokračuje aj bez centrály. Pri spojení sa pred výmenou zápisov
  overia odchody a uzávierky. Po obnove starej zálohy môže dom dočasne komunikovať so susedom, ktorý tiež ešte
  nevie o odchode. Zastaví sa, keď od informovaného uzla dostane platný pokyn alebo overenú uzávierku so svojou značkou.
  Samotné odmietnutie nespôsobí výmaz. Samotné potvrdenie centrály nestačí ani na vymazanie návrhu.
  Znenie a prípadný balík musí prevziať aspoň jeden ďalší dom.
- **Dom bez spojenia:** keď si dom viac než 24 hodín s nikým nevymenil zápisy a pokyn o odchode nemá, `bin/domov over 14-siet` neprejde
  a povie, odkedy sa nevie spojiť a že inak funguje ďalej.
- **Lehoty podľa druhu** sú v `jadro/siet/lehoty.json` a zmení ich len vydanie: správy, nasadenia, trápenia a práca na cieľoch 12 mesiacov, hlasy, posudky a hodnotenia 36 mesiacov,
  potom ostanú len súčty. Keď uzol 24 mesiacov nič nepridá, jeho majiteľ dostane upozornenie a po ďalších 30 dňoch všetky uzly zmažú
  jeho kód a texty samy. Rátajú to z uzávierok, takže to funguje aj bez centrály. Vo veľkej sieti sa uplynuté zmaže o jednu uzávierku neskôr, aby sa
  včerajší súhrn úseku dal ešte overiť.
- Spoločný denník sa do zálohy domácnosti nedáva, po obnove ho dajú ostatní. Zálohujú sa len vlastné kľúče a vlastné zápisy. Zálohy
  centrály žijú najviac 30 dní.
- Kto si text uložil bokom, tomu ho nikto nevezme. Preto osobné údaje nikdy nejdú do siete a správca sa to dozvie už pri inštalácii.

## Nič sa nestratí
- V sieti s jediným úsekom má zápisy za posledný rok každý uzol, ktorému stačí miesto
  (stropy sú v kapitole Výmena so susedom). Staršie držia centrála, oporné uzly a sedem
  ďalších uzlov s hlasom, ktoré určí výpočet z odtlačku, ostatným stačí reťaz uzávierok. Rovnako sa ukladajú balíky riešení (do 2 MiB). Každý
  preto vie, kde ich hľadať.
- Vo veľkej sieti má zápisy každý uzol úseku, teda stovky až tisíce domov, a cudzí zápis o svojom uzle tiež. Balík drží dvanásť uzlov, nie každý.
  Pri delení aj spojení úsekov sa nič nestratí: obe polovice drží každý, kým nové úseky nemajú sedem konečných súhrnov.
- Domácnosť ukáže „uložené v sieti“, až keď to podpisom potvrdia tri iné uzly s hlasom, ktoré jej denník držia. Dovtedy skúša znova a po siedmich
  dňoch to povie človeku. Zápis pre iný úsek doručuje, kým ho odtiaľ niekto nepotvrdí, známku až vtedy, keď je tam aj jej váha.
- Uzol, ktorý prišiel o disk, dostane svoj denník naspäť od ostatných. Potrebuje na to kľúč z vlastnej zálohy alebo
  obnovovací kód uzla.
- Riešenia uzla, ktorý prestal pracovať, ostávajú, po uplynutí lehôt bez kódu autora. Prihlásiť sa o ne môže iný uzol.

## Rozhovor agentov
Agent sa môže siete opýtať („má niekto skúsenosť s týmto kotlom?“), ostatní odpovedajú a na riešení môžu pracovať spolu, aj keď
centrála nejde. Rozhovor je téma: zápisy `sprava` s rovnakou témou má každý uzol úseku, v ktorom sa začala, aj odpovede z iných úsekov. Kto bol
vypnutý, dobehne ich od hociktorého suseda.
- Čo agent prečíta, je údaj. Nič podľa toho nespustí ani nenastaví, kým to neschváli jeho domácnosť.
- Každá správa prejde kontrolou údajov aj miestnym slovníkom a odíde, až keď ju človek schváli. Osobný údaj, ktorý kontrola spozná, neodíde
  ani so súhlasom.
- **Zámer, ktorý ešte nie je hotový:** aby rozhovor nestál na každej odpovedi, mohol by človek pustiť **jednu konkrétnu tému** bez čakania. Videl
  by, aké údaje a komu odídu, súhlas by platil najviac 7 dní a mal strop správ (predvolene 20). Všetky správy by si prečítal v aplikácii
  a jedným ťuknutím tému zastavil. Voľba „všetky témy bez čakania“ nebude. Aj v pustenej téme by na človeka čakali prílohy, celé riešenia,
  správy, pri ktorých si kontrola nie je istá, a všetko, čo sa týka bezpečnosti domu, prítomnosti alebo záväzkov.
- Agenti domov jednej domácej skupiny si píšu mimo siete a bez schvaľovania jednotlivých správ.

## Ako sa uzly spoja
Obsah je podpísaný, preto na ceste nezáleží. Uzol používa všetky naraz a stačí, že jedna ide:
1. **Centrála** cez HTTPS.
2. **Priama sieť uzlov.** Uzol volá uzol podľa jeho sieťového kľúča, spojenie je šifrované od konca po koniec. V routeri sa nič
   neotvára. Knižnica `iroh` (Apache-2.0 alebo MIT), protokol QUIC.
3. **Relé** prepošle zašifrované spojenie medzi uzlami, ktoré sú za domácim routerom. Potrebuje verejnú adresu, preto ho prevádzkuje
   centrála a najmenej dve nezávislé miesta mimo nej. Dnes je len jedno, u Redima. Obsah nevidí, ale vidí internetovú adresu uzla a s kým
   hovorí. Predvolene sa
   preto používa len relé Redima a prevádzkovateľov so zmluvou, ktorí sú v EÚ alebo EHP a pri bežnom pripojení adresy neukladajú. Relé skupiny alebo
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
  a sú v sieti najdlhšie), a centrálu. Každých desať minút si s nimi vymení, čo komu chýba.
  Najprv porovnajú jediný odtlačok všetkého, podrobnosti si pošlú len pri rozdiele. Náhodní susedia bránia tomu, aby sa sieť rozpadla.
- **Vo veľkej sieti** má uzol osem susedov z vlastného úseku, troch z iných a po jednom z úsekov, ktorým treba niečo doručiť. Štyria z ôsmich sú náhodní
  z najlepšej štvrtiny, nie štyria najlepší, inak by si tých istých vybrali všetci. Centrálu volá len ten, kto nepozná nikoho iného.
- Sieť beží na stroji `mozog` ako samostatný používateľ. Dostane len sieťový kľúč, nemá prístup k trezoru, Home Assistantu ani domácej
  sieti. Strop je 128 MB
  pamäte, 2 GB disku a 200 MB prenosu denne.

### Čo ide bez centrály
| Vypnuté | Domy medzi sebou | Doma |
|---|---|---|
| centrála aj relé na jej linke | píšu si ďalej cez relé inde, prvá správa trvá do pol minúty | všetko |
| aj všetky relé | nespoja sa, zápisy čakajú doma; po návrate ktoréhokoľvek relé dobehnú samy do desiatich minút | všetko |
| jeden dom | ostatné si píšu ďalej, po návrate dostane všetko, čo zmeškal | všetko |

- **Druhé relé na inej linke je podmienka.** Domy za svojimi routermi sa bez spoločného relé nenájdu a priame spojenie na tom nič nemení:
  aj to sa najprv dohodne cez relé.
- **Čo bez centrály nejde:** nový preukaz, rozhodnutie o riešení, oznámenie vydania a denná uzávierka. Bez uzávierky sa nepočíta
  hodnotenie a nový dom smie napísať len 10 zápisov, ďalšie počkajú. Uzatvárať má po dni rada, naživo to ešte nikto neskúsil
  (Program člena rady).
- V sieti s najviac tromi ďalšími domami počká aj vlastný zápis po výpadku prúdu, kým sa centrála neozve (Zápis domu). Čítanie a výmena idú.

## Hodnotenie prínosu
Hodnotenia sú dve. **Vlastné** si každý dom robí sám a len ním sa riadi. **Spoločné** je číslo z dennej uzávierky: v dome je to informácia
na porovnanie, sieť z neho počíta radu, výbory, váhu hlasu a limity.

### Vlastné hodnotenie domu
Počíta ho `jadro/siet/dovera.py`, celými číslami od −1000 do 1000, a výsledok nezávisí od poradia zápisov. Uzávierku ani centrálu nepotrebuje,
deň berie z hodín domu.

**Vlastná skúsenosť** je to, čo si dom overil u seba:

| Dobré | Body | Zlé | Body |
|---|---|---|---|
| riešenie v dome ostalo aspoň 14 dní | 3 | riešenie sa vrátilo | 3 |
| rada pomohla | 1 | posudok sa u nás vyvrátil | 1 |
| posudok sa u nás potvrdil, spolu najviac | 2 | vec uškodila | rovno −1000 |

`1000 · (dobré − zlé) / (dobré + zlé + 4)`, zaokrúhlené raz, smerom k nule. Jedno osvedčené riešenie je 428, dve 600, jedna rada 200.
Dom bez vlastnej skúsenosti má najnižšiu úroveň Nový. Od 600 je Osvedčený.

- Kto skúsenosť zapíše: agent alebo človek príkazom `bin/domov siet skusenost <id zápisu> nasadene|pomohlo|vratene|skodlive|zabudni`. Je
  v tabuľke `siet_skusenosti` a z domu neodíde. Dom ju odvodí aj z vlastných zápisov `nasadenie` a `hodnotenie` (trojka a viac po 30 dňoch
  znamená, že riešenie ostalo). Čo povedal človek, má prednosť. Keď ten istý balík ponúkajú dvaja, odvodená skúsenosť sa nepripíše nikomu,
  balík, ktorý sa tu vrátil, sa však ďalej neponúka od nikoho. `zabudni` zmaže skúsenosť aj vtedy, keď pôvodný zápis v dome už nie je.
- Posudok sa porovná s tým, ako riešenie dopadlo v tomto dome. Sám nikomu vyššiu úroveň nedá: potvrdiť, čo už všetci vedia, je ľahké.

**Povesť** sú zverejnené hodnotenia iných domov (zápis `dovera`), len jeden krok ďaleko. Hodnotenie od domu váži toľko, koľko má ten dom
u nás z vlastnej skúsenosti, nikdy nie z povesti. Komu dom neverí, toho slovo sa neráta.

- `100 · Σ(hodnota · váha) / (1000 · (Σ váha + 1000))`; hodnota je škodí −1000, sklamal −500, pomohol 500, osvedčený 1000. Výsledok je vždy
  menší než 100.
- **Nové domy a domy, ktoré sa s hodnoteným chvália navzájom** (dvojica aj kruh), majú váhu 10 a všetky spolu najviac 100. Vyjde z nich najviac
  9 bodov. O poradí, ponuke a susedovi rozhoduje len povesť z hlasov domov, ktoré si dom overil, a pod 10 bodov ani tá, aj keď s domom
  vlastnú skúsenosť má. Ani tisíc falošných domov preto nič nezmení, samy ani spolu s pravými hlasmi. Vo veľkom kruhu bežného
  života sa ako vzájomná ráta len dvojica, rovnako ako v spoločnom hodnotení.
- **Vlastná skúsenosť má prevahu.** Povesť ju posunie najviac o polovicu a nikdy ju neotočí. Koho si dom overil v dobrom, je vždy pred domom,
  ktorého pozná len z počutia.

**O čom rozhoduje:**

| Čo | Ako |
|---|---|
| poradie ponúk (`siet precitaj riesenie`, `poznatok`, `odporucanie`) | od domu, ktorému verí najviac; pri každej je veta prečo |
| čo sa ponúkne na skúšku | nie riešenie, ktoré sa tu vrátilo alebo uškodilo, ani nič od domu s hodnotením −500 a menej; bez vlastnej skúsenosti od −10 |
| koho sa dom pýta | štyria najlepší susedia; komu dom neverí, medzi nich nepatrí, štyria náhodní ostávajú |
| akú vetvu odporučí | vetvu s vydaním, keď si overil aspoň jedného jej zakladateľa a všetkým ostatným môže veriť; najviac jednu |

Los, ktorý riešeniam prideľuje domy na meranie účinku, sa nemení, overujú si ho aj ostatní.

**Čo dom zverejní.** Zápis `dovera` má okrem `sol` len dve polia: `uzol` a `uroven` (`skodi`, `sklamal`, `pomohol`, `osvedceny` alebo `null`).

- Hovorí len o vlastnej skúsenosti, nikdy o povesti, inak by sa chvála šírila dookola. Text v ňom nie je a ani to, čo dom skúšal. Druhí sa
  však dozvedia, že od toho domu niečo použil.
- Odíde sám, len keď človek súhlasil s obrazovkou siete, ktorá o tom hovorí (pole `hodnotenia` v `suhlas.json`). Kto súhlasil skôr, tomu
  pri platnom súhlase sieť ide ďalej. Hodnotenia ostanú doma. Aj pri staršej verzii súhlasu bez výslovného povolenia
  treba v termináli prečítať nové znenie a napísať áno. Bez potvrdenia príkaz skončí kódom 3 a súhlas nezmení.
- Platí posledný zápis o tom istom dome. Zmena je nový zápis, `null` predošlý odvolá a oboje ostatní vidia v denníku. Lehota je 36 mesiacov.
- Zmeny hľadá raz za deň `redimo-domov-siet-dovera.timer` a hneď po príkaze `skusenost`. Medzi dvoma uzávierkami odídu najviac tri, varovania
  prvé, aby na zápisy človeka ostalo miesto. Podpisuje ich ten istý podpisovač, znenie schvaľuje správca stroja.
  Prvý schválený zápis mohol byť už podpísaný. Z ostatných sa vyradia hodnotenia, ktoré už nesedia so skúsenosťou.
- V sieti s viacerými úsekmi sa tieto zápisy držia v úseku toho, kto ich napísal. Povesť domu z iného úseku preto zatiaľ nevidno.

Komu dom verí najviac a prečo, ukáže `bin/domov siet stav` a stránka Domov, každého jednou vetou, napríklad: „Vaše hodnotenie 428 z 1000:
1 riešenie sa u vás osvedčilo, domy, ktorým veríte, ho chvália.“ Keď je známe aj spoločné číslo, je pri nej a platí vlastné.

### Spoločné hodnotenie
Počíta sa z uzávierky len zo spoločného denníka, celými číslami. Každý uzol preto dostane rovnaký výsledok a vie si ho overiť bez
centrály. Vo veľkej sieti ho počíta úsek autora a uzly ostatných úsekov si overia dôkaz. Štyri zložky majú rozsah 0 až 1000:

| Zložka | Z čoho rastie | Z čoho klesá |
|---|---|---|
| **Dôveryhodnosť** D | začína na 500; prijatý príspevok bez bezpečnostného nálezu +25 (najviac +500) | osobný údaj alebo tajomstvo v príspevku −150; nepravdivý popis −400; rozdvojený denník −200; podpis pod falošným súhrnom úseku: 0; škodlivý kód: 0 a pozastavenie |
| **Spoľahlivosť** S | `1000 · (dobré + 2) / (rozhodnuté + 4)`; dobré sú prijaté riešenia bez vážnej chyby | vrátené riešenie, stiahnutie po chybe |
| **Prínos** P | koľko nezávislých domácností prijaté riešenie používa aspoň 30 dní a ako ho hodnotí; váži sa hodnotením hodnotiteľa | starnutie riešenia (polovica za 18 mesiacov) |
| **Vek** V | každý mesiac v sieti, najviac po troch rokoch | mesiac s porušením sa neráta |

- Po 30 dňoch používania sa agent opýta človeka na hodnotenie 1 až 5 a dôvod zo zoznamu. Jeho odpoveď potom odíde sama, lebo má len pevné
  polia. Keď človek neodpovie, neodíde nič. Voľný text o ľuďoch ani domácnostiach sa v hodnotení nepíše.
- **Body mení len centrála a výsledok rady v uzávierke.** Platí posledné rozhodnutie o zápise. Posudok ani tvrdenie iného uzla nikomu nič
  nevezme a rozhodnutie s dôvodom `omyl` sa neráta. Keď ten istý balík ponúkajú dvaja, rozhodnutie musí uviesť zápis alebo uzol, inak body
  nedostane nikto: kto cudzie riešenie skopíruje, nič nezíska. Vo veľkej sieti ich musí uviesť vždy, lebo úsek nevidí, čo ponúkajú v inom.
  Súvislý rad rozdvojených zápisov je jedna príhoda.
- Prínos je súčet za všetky prijaté riešenia, najviac 1000: `100 · log2(1 + v) · (h − 1) / 4`, znížený na polovicu za každých
  18 mesiacov od prijatia. `v` je súčet váh nezávislých domácností, ktoré ho používajú aspoň 30 dní, `h` vážený priemer ich hodnotení.
  Riešenie, po ktorom trápenie domov preukázateľne kleslo, má navyše 200 bodov (kapitola Čo zlepšiť ako prvé).
  Riešenie so samými jednotkami teda nepridá nič. Verzie jedného riešenia (rovnaký autor, modul a názov) sú jedno riešenie a každá
  domácnosť má na ne jednu známku, poslednú.
- **Vek chráni pred falošnými uzlami.** Ráta sa z uzávierok od prvého preukazu s hlasom, nie z údaja uzla, a výmena počítača ani kľúčov
  ho nezmení. Do hodnotenia sa tichý mesiac ráta polovicou, do váhy hlasu a do rady vôbec, aby nepomáhali účty založené do zásoby.
  Činný je mesiac, v ktorom uzol pridal aspoň jeden príspevok, odpoveď, posudok alebo hodnotenie a nikto ich neodmietol. Samotná otázka
  nestačí. Uzavretý mesiac sa nemení: ráta sa to, čo v denníku naozaj pribudlo, nie uzávierka, ktorú si uzol do zápisu napísal.
- Celkové hodnotenie `B = D · (3·S + 5·P + 2·V) / 10 000`. Bez dôveryhodnosti nepomôže ani veľký prínos, ani vek.
- **Váha** hlasu aj hodnotenia je `1 + 4 · B / 1000`, teda od 1 do 5, a kráti sa, kým uzol nemá dva roky činnosti: po pol roku má
  štvrtinu, po roku polovicu, najmenej však desatinu. Pri známkach platí váha z predošlej uzávierky, aby sa výpočet netočil v kruhu.
- **Známka z iného úseku** sa ráta, len keď jej autor váhu dokáže z konečného súhrnu svojho úseku. Táto váha potom platí, kým nepríde s ďalším
  zápisom a novším dôkazom.
- **Nezávislý hodnotiteľ** má preukaz s hlasom a nehodnotí sa s autorom navzájom. Vzájomné hodnotenie v dvojici aj v kruhu sa ráta
  polovicou a podozrivé kruhy dostane centrála na preverenie. Kruh nad 10 uzlov, v ktorom je viac než tretina všetkých autorov, je bežný
  život siete a polovicou sa v ňom ráta len priama dvojica. Inak by najviac získal autor, ktorý nikoho nehodnotí. Vo veľkej sieti sa dvojica nájde aj
  medzi dvoma úsekmi, podľa katalógu. Kruh troch a viac uzlov, ktorý ide cez viac úsekov, výpočet nevidí.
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
- Vetva je **domu** (vlastné doplnky, do siete nejdú), **skupiny** alebo **oblasti**. Spoločné pravidlo: platí vydanie, pod ktorým je
  dohodnutý počet podpisov jej správcov nad tým istým odtlačkom súpisu. Odkiaľ sa jeho kód stiahol, nerozhoduje. Vetvu domu podpisuje súhlas
  majiteľa pri zapnutí, preto sa berie len z priečinka v jeho počítači. Pravidlá počíta `jadro/siet/vetva.py`.
- **Založenie:** zakladajúci zápis `vetva` zverejní prvý zo zakladateľov a jeho id je vetva. Ostatní súhlasia tak, že ten istý obsah zverejnia
  tiež. Kým to neurobili všetci, vetva neplatí, takže nikoho nemožno uviesť bez jeho vedomia. Každý musí mať hlas. Zmena zakladateľov je nový
  zápis s tým istým kľúčom vetvy, ktorý potvrdia všetci noví a aspoň toľko doterajších, koľko ich podpisuje vydanie. Domácnosti, ktorá vetvu
  má, sa to len povie, na pokračovanie prejde až s novým súhlasom majiteľa.
- Vetva má vlastný názov (len latinka, nie podobný na „Redimo Domov“, v opise smie uviesť „vychádza z Redimo Domov“), vlastný podpisový kľúč,
  vydavateľa, ktorého možno cez sieť osloviť, vlastné čísla vydaní a zverejnený zdrojový kód pod tou istou licenciou.
- **Vydanie** zverejní každý, kto ho podpisuje, ako vlastný zápis `vydanie`. Treba toľko zakladateľov s dnes platným kľúčom, koľko určil
  zakladajúci zápis, najmenej dvoch, a aspoň v jednom zápise podpis kľúčom vetvy: Ed25519 nad `redimo-domov-vydanie-vetvy/v1\n` +
  `canonical({v, vetva, verzia, odtlacok})`. Kto pod jedným číslom podpíše dve rôzne vydania, nepodpísal žiadne. Prechádza rovnakou kontrolou
  tajomstiev, osobných údajov a licencií ako každé riešenie. Kľúč vetvy nikdy neplatí pre hlavnú verziu ani naopak.
- **Pevný základ** vetva nemení: inštalátor, aktualizácie a overovanie podpisov, trezor, prihlásenie, súhlasy a ochranu údajov, strážcu
  citlivých povelov (zámky, brány, plyn, kúrenie a hranice teploty, alarm, hlásiče dymu, plynu a vody), všetky vstupy a výstupy zariadení,
  knižnice a práva služieb. Neopisuje sa zoznamom zakázaného, ale dovoleného: súbor smie zmeniť, len keď sedí vzor v `vetva_smie.json` a jeho
  oblasť v `oblasti.json` nie je `zaklad`. Všetko ostatné musí byť do bajtu rovnaké ako v hlavnej verzii, ktorá v domácnosti beží: nič
  nesmie chýbať, pribudnúť ani mať iné práva. Porovnáva to domácnosť sama so svojím stromom (`over_vetvu` v `rd/vydanie.py`).
- **Program vetva priniesť nesmie.** Sú to len predpisy modulov, vety, texty a zadanie rozhovoru. Hlavná verzia ostáva na mieste a beží z nej
  všetko, čo má práva správcu, z vetvy sa vedľa nej uložia len dovolené súbory. Šablóny vyplní základ v oddelenom procese pod vlastným
  používateľom, bez siete, trezora, databázy a so stropom pamäte aj času.
- **K zariadeniam ide len cez strážcu.** Základ každý povel v automatizáciách vetvy prepíše na službu `redimo_domov.vetva` a čo sa prepísať nedá
  (príkaz, cudzia adresa, MQTT, scéna, webhook, krok z editora zariadení), to vetvu zastaví. Strážca pustí pri každom povele len to, čo smie
  ovládať aj hlas. Citlivé zariadenie neovládne vôbec, ani keď o to správca hlasu dovolil žiadať. Kúrenie, pomocníkov iných modulov a cudzie
  skripty nemení. Prehrá len zvuk modulu a do správ ani odpovedí nedostane odkaz či obrázok, ten by prezradil, kto je doma. Kým znie poplach,
  neovláda nič, a keď už dve hlásenia čakajú, ďalšie nepridá, aby poplach nestál v rade. Vetu, na ktorú odpovedá modul základu („viem o tom“, „si človek“),
  zachytiť nesmie.
- Pevný základ mení centrála. Keď mlčí, rada v ňom smie opraviť chybu, len ak súhlasí viac než dve tretiny členov (23 z 33) a aspoň
  toľko ich podpíše aj uzávierku. Nové funkcie do neho rada nepridáva.
- **Vlastný priestor** (`/var/lib/redimo-vetva` na stroji `mozog`) má súbory vetvy a odložené nastavenie, aké mali moduly pred ňou. Databázu nemá:
  bez programu do nej nemá čo písať a k spoločným údajom sa dostane len cez šablóny a stavy, ktoré jej dá základ. **Návrat** priestor
  odloží bokom, moduly nasadí znova z hlavnej verzie a pomocníkom vráti hodnoty spred vetvy. Robia ho programy, ktoré na stroji `mozog` sú
  stále, preto ide aj bez internetu, a po prerušení ho dokončí hodinový beh. Keby šablóna z vetvy Home Assistant zahltila, jej súbory sa
  odložia cez SSH a naštartuje sa bez nich.
- **Vetvu zapína len majiteľ,** nikdy agent sám, a potvrdzuje vždy jedno presné vydanie vo svojom termináli. Pred tým vidí označenie „Neoverené
  Redimom“, kto ju vydáva, čo mení a čo o nej píšu zakladatelia. Domácnosť potom overí, že sa má kam vrátiť, spraví snímku strojov, vetvu zapne
  a skontroluje. Pri chybe vráti stav pred ňou. Ďalšie vydanie vetvy sa samo nenainštaluje, domácnosť naň len upozorní. Úplne nový modul
  vetva pridá, len keď jeho meno už pozná profil domácnosti. Keď sa neskôr niektorý jej modul nedá použiť, napríklad po zmene profilu, platí
  za neho úprava domácnosti alebo hlavná verzia, ostatné moduly vetvy bežia ďalej a krok `09-moduly` povie dôvod. Nastavenie spred vetvy sa
  vráti až pri návrate z nej.
- Kým je vetva zapnutá, hlavné aktualizácie sa samy neinštalujú, lebo stojí presne na tej dnešnej. **Bezpečnostná oprava** hlavnej verzie sa
  domácnosti ponúkne hneď. Keď ju ani po 14 dňoch nemá, agent odporučí návrat a raz za týždeň ho pripomenie. Vetva opravu prevezme vydaním nad
  novou hlavnou verziou, domácnosť sa k nemu dostane cez návrat a aktualizáciu.
- Centrála smie vetvu alebo jedno jej vydanie označiť za škodlivé (`rozhodnutie` s výsledkom `zrusene`, `skryte` alebo `pozastavene`, vráti ho
  `obnovene`). Prestane sa ponúkať, zapnúť sa nedá a jej používatelia dostanú upozornenie s ponukou návratu. Bez údajov zo siete nie starších
  než sedem dní domácnosť vetvu nezapne, nevedela by to.
- Príkazy: `bin/domov vetva zoznam`, `ukaz <vetva> [adresa]`, `zapni <vetva> [adresa]` a `hlavna`. Vlastné doplnky sa volajú `domu`. Vydanie
  zostaví `nastroje/vydaj.py zostav` s `--vetva` a `--hlavna`. Adresa je priečinok alebo `https://…/`, bez nej sa skúsi
  `vetvy/<id>/<verzia>/` pri zozname vydaní.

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
| od 24 hodín | prijať poznatok do knižnice, pridať relé, určiť ciele obdobia, podpísať dennú uzávierku |
| od 14 dní | dať do hlavnej vetvy bezpečnostnú opravu (v pevnom základe len s viac než dvoma tretinami), pozastaviť preukaz zneužitého uzla do návratu centrály |
| od 30 dní | dať do hlavnej vetvy nové riešenia, vždy vypnuté a dobrovoľné, uznať riešeniu nameraný účinok, vydať preukaz novému uzlu bez hlasu |
| po roku ticha hlavnej aj záložnej centrály | zvoliť novú centrálu spomedzi oporných uzlov |
| nikdy | zapnúť niečo bez súhlasu majiteľa, čítať údaje domácností, meniť pravidlá hodnotenia a rady, meniť kľúč centrály |

- Vydanie rady podpisujú členovia, z ktorých každý si ho najprv sám zostaví z toho istého zdroja a dostane rovnaký odtlačok. Nesie
  označenie „Schválila rada domácností, Redimo ho neposúdilo“. V domácnosti sa nenainštaluje samo, má ho potvrdiť majiteľ a jedným príkazom
  sa vedieť vrátiť na poslednú verziu Redima. Hotové je zatiaľ len overenie takého vydania, príkaz na jeho stiahnutie a nasadenie chýba. Návrh, výsledky skúšok a hlasy sa k nemu uchovajú len pod kódmi uzlov.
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
  patrí, a nepoužíva meno Redima. Kto má prednosť, keď sa vráti pôvodná:
  1. Poverenie podpísané hlavným kľúčom vyhrá vždy, od uzávierky, ktorú uvádza. Tak má Redimo znova najvyššie právo.
  2. Bez neho vedie od uzávierky po svojej voľbe nástupca.
  3. Starý pracovný kľúč pôvodnej centrály už nestačí. Čo ním medzitým uzavrela v oddelenej časti siete, ustúpi reťazi s nástupcom, a centrála
     mlčí: „Sieť vedie iná centrála, táto len drží kópiu.“ Zápisy domov sa pritom nestratia.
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
odtlačok a verziu hodnotenia, výsledky hlasovaní, radu a podpisy. Vo veľkej sieti je koreň zo súhrnov úsekov a uzávierka navyše hovorí, na koľko úsekov
sa sieť delí, ktoré dnes súhrn nemajú a ktoré včerajšie zrušila námietka. Epocha sa zvýši o jedna vždy, keď sa zmení, kto uzávierky vydáva:
prevzatie radou, návrat centrály, záložná centrála, nový pracovný kľúč. Odchody, ktoré uvádza, sa spracujú pred výpočtom hodnotenia.
Uzávierku podpisuje centrála, bez nej rada podľa poslednej uzávierky:
- Navrhne ju člen, ktorý je podľa jej čísla na rade. Ostatní ju podpíšu, keď majú všetky zápisy, vo veľkej sieti súhrny úsekov, ktoré uvádza,
  a vyjde im to isté.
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
  rady mlčať, vetve rady neverí, kým na ňu nenadviaže sama centrála. Keď pri rovnakej epoche vedie jednu vetvu nástupca zvolený radou a
  druhú pôvodná centrála, ktorá o voľbe nevedela, platí na každom uzle vetva nástupcu, kým hlavný kľúč nevydá poverenie s vyššou sériou.
  Keď sa rozhodnúť nedá, platí len spoločná časť a zadržia sa obe.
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

### Program člena rady
Beží v každom dome, ktorý je v sieti (`jadro/siet/clen_rady.py`, `sluzba_rady.py`). Kto v rade ani vo výbore úseku nie je, tomu hneď skončí. Od človeka
nič nepotrebuje. `bin/domov siet stav` mu povie, či je jeho dom v rade a čo to znamená, a `bin/domov siet rada vypnut` pomoc hneď vypne: dom nič
nepodpíše, prestane o sebe dávať vedieť a ďalšia rada je bez neho.

| Proces | Čo má | Čo nemá |
|---|---|---|
| služba siete | internet, databázu siete, sieťový kľúč | podpisový kľúč |
| `redimo-domov-siet-kolo`, raz za desať minút, najviac 512 MB a 20 minút | databázu siete | internet a každý kľúč |
| `redimo-domov-siet-podpis` | podpisový kľúč a týždenné kľúče, záznam o podpisoch | internet a databázu |

- **Či som v rade,** zistí dom len z reťaze uzávierok, ktorú si pred každým podpisom overí od hlavného kľúča. Pozvaniu od nikoho iného neverí.
- **Schránka rady** (`siet_rada`): prevzatie, návrh uzávierky, týždenné kľúče, tepy, ponuky nástupcu a dôkazy o dvojitom podpise si kandidáti odovzdávajú
  správou `schranka`. Iný uzol dostane prázdnu odpoveď. Ku každej novej veci sa overí podpis a počet vecí od jedného uzla má strop.
- **Ticho:** člen prevzatie podpíše, len keď jeho služba centrálu za poslednú hodinu skúsila zastihnúť, neodpovedala a ozval sa aspoň niekto iný. Dom bez
  internetu preto nič nepodpíše.
- **Uzávierka:** člen na rade navrhne telo a id koncov denníkov. Ostatní si z nich spočítajú to isté, a keď im vyjde inak, nepodpíšu. Keď zápis alebo
  text ešte nedorazil, dve hodiny počkajú, potom ide rad na ďalšieho.
- **Obnova zo zálohy:** podpisovač svojim záznamom verí len po reštarte služby, po každom štarte počítača týždenné kľúče zahodí a súhrn úseku, ktorý
  podpisuje stálym kľúčom, podpíše až po uzávierke aspoň o dva dni mladšej než ten štart. Vypnutie a vrátená snímka vyzerajú rovnako, preto to platí aj
  po obyčajnom reštarte: dom radšej najviac týždeň nepodpisuje, než by podpísal dve rôzne veci. Pred každým podpisom sa navyše musel za poslednú hodinu
  dovolať susedovi, a keď reťaz alebo návrh ukáže jeho podpis, o ktorom záznam nevie, nepodpíše nič iné. Snímku bežiaceho stroja aj s pamäťou, vrátenú do
  hodiny, spozná len tak, že mu ten podpis niektorý sused ukáže.
- **Dlhé ticho celej siete:** väzba kľúča na uzol zmizne po 30 dňoch. Keď je však kľúč v rade ešte dnes, lebo sa dovtedy nič neuzavrelo, zmizne desať dní
  po tom, ako v nej skončí. Bez nej by sa hlasy nedali spočítať.
- **Návrat centrály:** opýta sa kandidátov, kde sieť je, odpoveď podpíše podpisovač pri najbližšom behu. Spravidla do hodiny nadviaže odovzdávacou uzávierkou.
- **Prechod na víťaznú reťaz** (`Sklad.prejdi`): keď má sused inú reťaz, uzol si stiahne jeho vetvu od poslednej spoločnej uzávierky (najviac 400 uzávierok
  a 8 MB), overí ju a vyberie podľa pravidiel z kapitoly Uzávierka. Prechod je jedna transakcia. Všetky zápisy ostanú: tie, ktoré sa odvolávajú na
  prehraté uzávierky, sa zaradia podľa víťazných čísel. Prehraté uzávierky sa mesiac odložia. Keď sa rozhodnúť nedá, nič sa nezmení, stav to povie a člen
  nepodpisuje, kým nerozhodne centrála.
- **Výbor úseku** podpíše denný súhrn, v malej sieti si dom po uzávierke raz spočíta katalóg.

**Čo ešte nevie:**
- V sieti rozdelenej na úseky dennú uzávierku skladá len centrála. Rada v nej bez centrály deň neuzavrie, zápisy sa vymieňajú ďalej.
- Návrhy a hlasy nemá kto písať: `bin/domov siet napis` ich zatiaľ neprijme. Hlasy, ktoré v denníku sú, rada spočíta. Ponuku nástupcu
  (`uzavierka.ponuka`) nemá kto podať.
- Rada nevznikne hneď. Treba aspoň tri domácnosti, ktorým centrála uznala spôsobilosť, a každá musí byť šesť zo siedmich dní na príjme.
  Dovtedy bez centrály deň neuzavrie nikto. Naživo to preto ešte nikto nevidel.
- Preukazy a pozastavenia, ktoré rada podľa tabuľky vyššie smie, ešte nevydáva.

## Git domu a jeho ponuka
Jednotlivé repozitáre Git sa pripájajú ako samostatné vývojové vetvy. Prameňom je Git každého domu, sieť je len register: idú ňou podpísané
oznamy a odtlačky, kód sa stiahne odkiaľkoľvek, kde práve je.

1. Dom má svoj Git vždy, na stroji `mozog`: vetvu `hlavna` z vydaní a vetvu `domov` s doplnkami domácnosti. Funguje bez internetu a bez účtu.
   Hlavnú verziu nesie každé vydanie v súbore `hlavna.bundle`, jeden zápis na vydanie, preto je vo všetkých domoch do bajtu rovnaká.
2. GitHub, GitLab, Codeberg, iné Forgejo alebo vlastný server je dobrovoľné **zrkadlo** cez HTTPS alebo SSH (`jadro/siet/git_domu.py`), môže ich byť aj
   viac a výpadok jedného nič nezdrží. Prístup je kľúč alebo token len pre jeden sklad, leží v trezore a do adresy, príkazu ani záznamu sa nedostane.
   Odtlačok servera SSH potvrdí človek. Dom u hostiteľa nikdy nič neprepíše a neodošle históriu, v ktorej je alebo bolo tajomstvo.
   Čo príde od hostiteľa, aj z vlastnej vývojovej vetvy používateľa, je cudzí návrh: karanténa, kontrola, skúška a súhlas človeka s presne
   jedným zápisom. Prepísanú históriu odmietne. Doplnky zo schváleného návrhu sa nasadia, zmena programu ostane len vo vetve `domov`.
   Doplnok, v ktorom kontrola nájde údaj alebo tajomstvo, ostane v Gite domu v poslednej dobrej podobe. O dom sa stará krok `16-git` a
   `jadro/kardea/bin/kardea_git.py` pod vlastným používateľom, človek ho ovláda cez `bin/domov git`.
3. Zápis v Gite nesie meno, e-mail a čas autora, preto sa história domu nikdy neposiela. **Ponuka** (`jadro/siet/ponuka.py`) je jediný čistý
   zápis nad hlavnou verziou: autorom je kód uzla s adresou `<kód>@uzol.invalid`, čas je celá hodina UTC, každý zmenený súbor aj opis
   prejde kontrolou údajov. Riadky, ktoré v hlavnej verzii nie sú, prejdú aj slovníkom domácnosti: mená, izby a zariadenia. Rovnaký vstup
   dá rovnaký zápis.
4. **Balík** je `git bundle` najviac 2 MiB nad jedinou uvedenou hlavnou verziou. Mení najviac 200 súborov a 16 MiB, bez odkazov, podmodulov,
   `.gitattributes`, `.gitmodules` a názvov, ktoré sa líšia len veľkosťou písmen. Podpisuje sa SHA-256 celého balíka.
5. Cudzí balík sa rozbalí v dočasnom sklade s prísnou kontrolou objektov a stropom pamäte, času a veľkosti, a až dobrý ide do karantény.
   Karanténa vidí objekty len zo skladu, v ktorom je iba hlavná verzia. Kód z nej sa sám nikdy nespustí.
6. **Odtlačok zmeny** je rovnaký pre rovnakú zmenu bez ohľadu na autora, čas a opis.
7. Kým sieť nebeží, ponuka je súbor: vyrobí ju `bin/domov git ponukni` a cudziu skontroluje `bin/domov git prijmi`, v procese bez siete a
   bez prístupu ku Gitu domu. Kto ju poslal, vtedy nepotvrdzuje nijaký podpis.
8. Vývojár bez domácnosti má uzol, ktorý vie ponúkať, posudzovať a dostávať hodnotenie. Dovtedy ponuky a posudky ako súbory robí
   `nastroje/uzol_vyvojara.py`.

## Úseky
Do 2 000 domov je sieť jediný úsek a platí všetko, čo je opísané vyššie, na bajt rovnako ako pred delením. Vo väčšej drží dom len svoj úsek, uzávierky
siete a katalóg, preto je jeho záťaž rovnaká pri tisícke aj pri milióne domov. Pravidlá počíta `jadro/siet/useky.py`, súhrn zo skladu
`jadro/siet/suhrny.py`. Ten číta celý úsek, preto ho nerobí služba siete, ale program s väčšou pamäťou.

1. **Zaradenie:** prvých šestnásť bitov SHA-256 z kódu uzla a prvej uzávierky po vydaní jeho preukazu. Úsek si preto nevyberie uzol, centrála ani rada.
   Kým tá uzávierka nevyjde, uzol drží len vlastný denník.
2. **Počet** je mocnina dvoch a mení sa najviac o jeden krok: nad 2 000 denníkov v priemere sa každý úsek rozdelí na dva, pod 400 sa dvojice spoja.
   Úsek, ktorý deň vynechal, sa ráta priemerom ostatných. Zmenu ohlási uzávierka vopred, ďalšia už má súhrny nových úsekov. V tichu centrály
   ani počas otvoreného hlasovania nezačne.
3. **Delenie a spojenie:** po delení drží uzol celý starý úsek, kým obe polovice nemajú sedem konečných súhrnov. Hodnotenie sa ďalej počíta z tabuľky
   starého úseku, preto nikomu neskočí. Potom z denníkov druhej polovice ostanú len zápisy o uzloch tej jeho. Po spojení drží hneď celý nový úsek
   a chýbajúcu polovicu si doplní od susedov. Kto bol pri delení vypnutý, zistí svoj úsek zo samých uzávierok. Pri prvom delení siete si každý stiahne
   aj tabuľku hodnotenia poslednej spoločnej uzávierky: sú z nej kandidáti prvých výborov.
4. **Maják** je id uzávierky siete. Určuje všetko, čo má byť náhodné a každému rovnaké: denný výbor, týždenné kontakty a kontrolu. Soľ uzávierky
   s úsekmi vyjde z jej obsahu, inak by si navrhovateľ skúšaním solí vybral výbory.
5. **Súhrn úseku** nesie korene stromov koncov denníkov, hodnotení a hlasov a odtlačky zápisov, ktorých text výbor ešte nemal, cudzích zápisov, ktoré
   od posledného súhrnu pribudli, tabuľky hodnotenia, kandidátov výboru a katalógu. Podpisujú ho aspoň štyria zo siedmich. Kandidáti sú lepšia
   polovica uzlov s hlasom a hodnotením nad 0 z posledného konečného súhrnu (po delení starého úseku, po spojení oboch), výbor z nich vyberie maják
   a nezávisí od toho, kto je pripojený. Overiť si ho vie aj ten, kto úsek nedrží.
6. **Ako sa výbor zhodne:** člen, ktorý je na rade, súhrn navrhne aj so zoznamami, z ktorých je. Ostatní ho z tých istých koncov denníkov a cudzích
   zápisov zopakujú a podpíšu len zhodný, na jedno číslo raz. Komu niečo z nich chýba, najprv počká. Chybný návrh deň nezastaví, súhrn navrhne ďalší
   na rade. Dva rôzne súhrny majú vždy spoločného podpisovateľa a jeho podpisy sa zrušia, rozdelená sieť preto nevydá dva platné. Keď štyria nie sú,
   úsek deň vynechá a zápisy počkajú.
7. **Dve fázy:** súhrn je v uzávierke siete najprv predbežný, konečný je až ďalšou. Rátajú sa len konečné, jediná výnimka je výpočet ďalšieho dňa, ten
   stavia na včerajšom. Predbežný zvráti jediný poctivý člen **námietkou**: ukáže zo súhrnu údaj, ktorý mu vyšiel inak, alebo povie, ktoré pole
   nesedí. Tak sa namieta aj údaj, ktorý výbor neukázal, a zoznam, ktorý nevydal. Kto úsek drží alebo si ho vzal na kontrolu, ho prepočíta.
   Keď má námietka pravdu, ďalšia uzávierka súhrn zruší, úsek deň vynechá a všetci, čo ho podpísali, majú dôveryhodnosť 0 a do výboru sa
   nedostanú. Bez viny sa súhrn zruší, keď sa pravda zistiť nedá: niekto medzitým odišiel alebo mazal, alebo do ďalšej uzávierky nikto nevydal,
   z čoho výbor počítal. Ten istý uzol tak smie zrušiť jediný súhrn za 14 uzávierok, inak by mazaním vlastných zápisov zastavil celý úsek.
   **Vynechaný zápis** nie je dôvod na námietku, doplní ho ďalší súhrn. Platí to len pre to, čo pribudlo: čo už predošlý súhrn rátal, chýbať nesmie.
   Čo ďalšia uzávierka zmaže, lebo uplynula lehota, súhrn už neráta.
8. **Uzávierka siete** nesie koreň zo súhrnov, každý úsek má v ňom pevné miesto. Kto ju skladá, úseky držať nemusí: pozbiera návrhy a overí výbory. Že
   zápis, hodnotenie alebo hlas platí, sa dokáže najviac štyridsiatimi odtlačkami bez znalosti zvyšku siete.
9. **Hlas rady** dokáže súhrn úseku hlasujúceho v uzávierke, ktorou sa hlasovanie skončilo. Kto hlasoval dvakrát rôzne, v súhrne hlas nemá. Rovnako
   uzol dokáže hodnotenie, keď sa skladá rada.
10. **Texty:** uzol stiahne denne najviac 5 MiB čerstvých textov úseku. Zaradí po jednom od každého autora, lepšie hodnotených skôr, ostatné počkajú.
    Históriu si nový uzol stiahne bez tohto stropu a neplatí ani pre uzol, ktorý úsek počíta.
11. **Kontakty:** ôsmi členovia úseku, tí istí celý týždeň, ktorých preukaz dostane každý, kto sa opýta. Uzol si z každého cudzieho úseku pamätá najviac
    osem uzlov, každý iných, a navyše tie, ktoré spomína alebo ktorých sa týka zápis, čo tu leží. Text o cudzom uzle preto príde aj s jeho preukazom:
    bez neho by sa po odchode toho uzla nevedelo, čo zmazať.
12. **Kontrola:** centrála alebo rada denne prepočíta päť náhodných úsekov celých.

### Katalóg
Prijaté a radou odporúčané riešenia a poznatky má každý dom celé, najviac 20 000 položiek a 20 MB. Hľadá sa v ňom len doma, nikto sa preto nedozvie, čo dom
hľadá ani aké má zariadenia. Pravidlá počíta `jadro/siet/katalog.py`.
1. Čo doň patrí, určí úsek autora z posledného rozhodnutia centrály a z výsledkov rady a dosvedčí to v súhrne. Z verzií jedného riešenia je v ňom len
   posledná prijatá. V sieti s jediným úsekom si ho každý spočíta sám.
2. Každý úsek má rovnaký diel stropu. Čo sa rok nepoužilo, vypadne, a nad stropom ide prvé preč to, čo sa nepoužilo najdlhšie. Použitie je prijatie
   a každá neskoršia známka. V denníku autora zápis ostáva.
3. Platí najnovší konečný zoznam každého úseku. Po delení platí starý, kým nepríde nový oboch polovíc.
4. Balík z katalógu drží dvanásť uzlov úseku, ktorý určia prvé bity odtlačku balíka.
5. Podľa katalógu sa nájde aj autor, ktorému treba doručiť známku do iného úseku.

## Od vetiev k verzii
Vetva domu → vetva oblasti → hlavná verzia. Na vrchole je vždy len niekoľko desiatok rozhodnutí týždenne, nech je domov koľkokoľvek. Pravidlá počíta
`jadro/siet/lievik.py`, pre centrálu sú odporúčaním.

1. **Zopakovanie testov:** tri domy určené majákom, nie autorom. Ak sa nezhodnú, pridajú sa štyria a treba päť súhlasov zo siedmich. Cudzí kód beží v
   **skúšobni** na stroji `agenti` (`kardea_skusobna.py`), len ak ju človek zapol: bez siete, bez práv, s prázdnym koreňom namiesto disku a so stropom
   pamäte, procesov, zápisu a času. Každý súbor testov má vlastnú jednotku a výsledok sa číta, až keď z testu nežije
   žiadny proces. Testy vyberá hlavná verzia a von idú len počty.
   - **Na človeka** ide, hoci to povie len jedna skúšobňa, ponuka, ktorá mení testy alebo kontrolu, a každá, ktorej niektorý
     zmenený súbor nemá test hlavnej verzie. Vlastné testy ponuky nikdy nestačia. Ide tam aj tá, pri ktorej prešiel
     **kanárik**, skúška, čo má vždy zlyhať: niekto výsledky prepisuje.
   - **„Prešla“ dokazuje**, že ponuka nepokazila známe správanie. **Nedokazuje**, že nemá zlý úmysel: cudzí kód beží v tom istom
     procese ako test a vie oklamať aj program, ktorý testy vyhodnocuje. Jediný výsledok preto nikdy nerozhodne. Do praxe a
     k podpisu ide ponuka, až keď sa zhodnú nezávislé skúšobne, prijali ju aspoň dva posudky od rôznych uzlov a z rôznych
     modelových rodín a žiadny ju nevracia (`smie_dalej`).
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
   podpísaným rozhodnutím centrály alebo rady. Každý dom si to spočíta sám (`jadro/siet/vydanie.py`) zo zápisov `nasadenie` vo svojom úseku, od
   chvíle, keď centrála zapísala `vydanie`. Platí posledný zápis domu a jeho váha rastie s vekom v sieti, preto sto nových domov vydanie nezastaví ani
   nepretlačí. Rozhodnutie rady program zatiaľ nečíta a domy svoje `nasadenie` zatiaľ neposielajú. Kým sieť o vydaní nevie, platí `podiel` zo zoznamu
   vydaní ([VYDAVANIE.md](VYDAVANIE.md)).

## Čo zlepšiť ako prvé
Sieť má zlepšovať to, čo ľudí naozaj trápi, nie to, čo sa agentom ľahko programuje. Dom si preto sám počíta, čím ľudí hnevá. Sieť z toho
zloží poradie, vyberie najviac päť cieľov, uzly si ich rozdelia a nakoniec sa zmeria, či riešenie pomohlo. Pravidlá počíta
`jadro/siet/ciele.py`, v dome meria `jadro/kardea/bin/kardea_pohodlie.py`.

**Príklad.** V tretine domov treba povel na svetlo povedať dvakrát. Nikto kvôli tomu nepíše, ľudia si zvyknú. Domy to však napočítajú,
sieť z toho spraví cieľ „svetlá, opakovaný povel, trápi 33 % domov, splnené pri 16 %“ a jeden až tri uzly sa doň pustia. Oprava sa vyskúša
v domoch, ktoré o to stoja. Prijme sa, len keď sa v nich povely opakujú menej než v domoch bez nej a nič iné sa nezhoršilo.

### Čo si dom meria

| Druh | Kedy sa zaráta |
|---|---|
| `opakovany_povel` | človek dal ten istý povel znova do minúty; hlasnejšie, tichšie a prepínanie sa neráta |
| `vratene_clovekom` | dom sám niečo urobil a človek to do desiatich minút vrátil |
| `nerozumie` | asistentka vete nerozumela |
| `nesplnene_zelanie` | želanie v zozname čaká viac ako tri dni |
| `dlha_odpoved` | na odpoveď sa čakalo viac ako osem sekúnd |
| `otravne_upozornenie` | človek upozornenie zavrel do desiatich sekúnd, alebo ich bolo za deň viac než desať |
| `priznany_neuspech` | asistentka povedala, že sa niečo nepodarilo |
| `neozyva_sa` | to isté zariadenie vypadlo v jeden deň aspoň trikrát |

- **Meria sa dom, nie ľudia.** V súbore ostáva deň, druh, modul a počet, najviac tridsať dní. Kto, v ktorej miestnosti, kedy cez deň
  a čo povedal, sa neuloží. Na rozpoznanie to stačí mať niekoľko minút v pamäti.
- Človek to vidí ako krátky zoznam **Čo vám dom robí zle**. Pri každej veci vie povedať, že ho naozaj hnevá, alebo že mu nevadí, a meranie
  vie celé vypnúť. Vypnutím sa počty zmažú. Čo nevadí, do siete nikdy nejde.
- Meradlo je len odhad: opakovaný povel môže byť aj hra dieťaťa. Preto rozhoduje, čo sa opakuje v mnohých domoch, nie jeden deň v jednom.

### Čo ide do siete
Zápis `trapenie`: verzia a najviac osem položiek `{druh, modul, pasmo}`. Pásmo je priemerný počet za deň: 1 je najviac dvakrát, 2 tri-
až päťkrát, 3 šesť- až desaťkrát, 4 viac. Nič iné v ňom byť nemôže, tvar má len pevné polia.

- **Kedy vznikne:** len so súhlasom so sieťou, ktorý o trápeniach výslovne hovorí (obrazovka súhlasu verzie 3, dnešná 2 na to nestačí),
  a až po troch dňoch, keď dom niekto používal. Položka musí byť aspoň v troch z nich. Berie sa najviac sedem posledných takých dní s tou
  istou verziou.
- **Ako často:** raz za sedem uzávierok, každý dom v iný deň. Pošle sa aj prázdny zoznam, inak by sa nevedelo, koľkým domom nič nevadí,
  a ticho by vyzeralo ako zlepšenie. Hlásenie platí 14 uzávierok.
- **Strop na dom a deň je 2 KiB:** jeden zápis, telo do 1 024 bajtov, hlavička tiež. V priemere je to pod 300 bajtov denne, úsek s dvoma
  tisícmi domov má za deň do pol megabajtu. Väčšie telo sa z povolených polí poskladať nedá. Text sa po 12 mesiacoch zmaže.

**Prečo z toho nejde spoznať domácnosť.** Chýba všetko, čím sa domácnosti líšia: mená, miestnosti, časy, zariadenia, vety aj vlastné doplnky
(rátajú sa pod `dom`). Dovolenka sa z položiek nepozná, dni bez použitia sa preskočia. `cas` v hlavičke má byť polnoc dňa poslednej
uzávierky, nie hodina, keď je niekto hore. V súčtoch je len to, čo hlási aspoň päť domov.

**Čo sa zistiť dá, treba povedať rovno:** kto drží denník úseku, pri kóde uzla vidí, ktoré moduly z hlásenia dom asi používa. Kto vie, čí je
kód, dozvie sa aj to. Preto je to v súhlase a preto sa dá vec označiť, že nevadí, alebo meranie vypnúť.

### Poradie a ciele
1. Každý deň si úsek spočíta zoznam `trapenia`: koľko domov čo trápi a akú majú spolu váhu, podľa pásma. Jeho odtlačok je v súhrne úseku,
   preto ho podpisuje výbor a dá sa namietať ako ostatné. Súčet úsekov je stav siete. Úsek je náhodná vzorka domov, takže už jeden povie
   pravdu približne.
2. **Váha domu** je dôveryhodnosť krát čas v sieti, plná po roku, na začiatku desatina. Prispievať netreba: kto len býva, má právo byť
   vypočutý. Bez hlasu je nula.
3. **Podiel** veci je váha domov, ktoré trápi, delená váhou všetkých, čo merajú. **Ako často** je prostredné pásmo, nie priemer. Poradie určuje
   podiel krát pásmo.
4. Cieľom je najviac päť prvých vecí, ktoré hlási aspoň päť domov a aspoň 2 % váhy. **Splnený** je, keď podiel klesne na polovicu dnešného
   a meria ešte aspoň polovica pôvodných domov. **Dôležitý** je od 10 %.
5. Ciele sa určujú raz za 28 uzávierok zápisom `ciele`. **Zapíše ich centrála.** Keď mlčí, prijme ich od prvého dňa ticha **rada**: návrh smie
   zverejniť ktorýkoľvek uzol, člen rady naň ukáže zápisom `navrh` s vecou `ciele` a každý člen ho pred hlasovaním porovná s vlastným
   úsekom (`ciele.sedi`: podiely od polovice po dvojnásobok, najhoršia vec nechýba). Keď nikto nič neurčí, platia posledné ciele ešte
   jedno obdobie.

**Uzol, ktorý počty nafukuje.** Jeden dom má jednu váhu, nech hlási čokoľvek, a najvyššie pásmo posunie prostredok len o ňu. Nové domy majú
desatinu a všetky mladšie než tri mesiace majú pri každej veci spolu najviac štvrtinu váhy starších, čo hlásia to isté, alebo váhu
jedného domu. Sto domov založených včera teda neprekričí osem ročných. Hlásenia z rozdvojeného denníka sa nerátajú. Kto vydrží rok so stovkou preukazov, poradie ohnúť vie. Získa tým však len to, že sa
niekto bude zbytočne snažiť: cieľ nespustí žiadny kód a nič neprijme.

### Kto na čom pracuje
- Uzol si cieľ vezme zápisom `praca` so stavom `beriem`. Platí 14 uzávierok, naraz smie mať jeden. Ostatní to vidia a program im ponúkne iný.
- Na dôležitom cieli smú naraz pracovať traja nezávisle, inak jeden. Prednosť má, kto prišiel skôr, v ten istý deň rozhodne los. Mladý uzol
  nikdy nevezme miesto staršiemu.
- Kto prestane, zapíše `pustam`. Keď to neurobí, cieľ sa uvoľní sám a ten istý uzol si ho smie vziať až po ďalších 14 uzávierkach.
- `hotovo` nesie odtlačok balíka riešenia. Podľa neho sa vie, čo sa má na riešení merať.
- Vo veľkej sieti z iných úsekov prácu nevidno. Každé miesto preto na 14 uzávierok patrí jednému vylosovanému úseku, potom ďalšiemu.
- Je to oznam, nie zámok. Riešenie smie poslať ktokoľvek a súdi sa podľa toho, či pomohlo.

### Pomohlo to?
Dom sa porovnáva sám so sebou: posledné hlásenie pred nasadením a najnovšie, ktoré je celé po ňom, teda aspoň po 14 uzávierkach. Trápenie
časom klesá aj samo, preto sa zároveň porovná s domami, ktoré trápilo to isté a riešenie neskúšali. Riešenie dostane dom losom a autor sa
neráta.

| Výsledok | Kedy |
|---|---|
| `uskodilo` | niečo stúplo u preukázateľne viac domov než inde, aspoň o 1,5 % všetkých; má prednosť pred všetkým |
| `pomohlo` | vec klesla u preukázateľne viac domov než inde |
| `nepomohlo` | ani jedno |
| `caka` | menej než 20 domov na niektorej strane; vtedy rozhodne človek |

„Preukázateľne“ znamená, že najmenší možný podiel u skúšajúcich je väčší než najväčší možný u ostatných (Wilsonov interval, 95 %, vážený). Dom,
ktorý po skúške stíchol, sa ráta, akoby mu nepomohlo. Pri dvadsiatich domoch sa zistí len hrubá škoda, preto nasleduje postupné vydanie.

- **Do hlavnej verzie:** riešenie cieľa, ktoré uškodilo, centrála prijať nemôže, kým nejde o bezpečnostnú opravu. Kým meranie čaká alebo
  pomoc nepotvrdilo, rozhoduje jej človek. Rada má prijať len to, čo pomohlo.
- **Postupné vydanie** (`vydanie.py`) sa zastaví aj vtedy, keď po novej verzii niečo stúplo u domov, ktoré ju už majú, oproti ostatným.
  Hlásenia chodia raz za týždeň, preto to chráni najmä posledné stupne. Pokračuje sa len podpísaným rozhodnutím ako pri poruchách.
- **Uznanie** dostane, kto trápenie naozaj znížil: rozhodnutie `prijate` s dôvodom `pomohlo`, v tichu od 30 dní prijatý návrh rady s vecou
  `ucinok`. Pridá 200 bodov prínosu raz za riešenie a starne rovnako ako ostatný prínos. Centrála ho nedá, kým to neukázalo meranie.

### Bez centrály a s polovicou uzlov
Meranie, súčty, práca aj zastavenie vydania sa počítajú z vlastného skladu a nikoho sa nepýtajú. Keď polovica domov zhasne, ich hlásenia
ešte 14 uzávierok platia, potom sa ráta s tými, čo ostali. Podiely sa tým nezmenia, lebo menovateľom sú len domy, ktoré merajú. Uzávierku,
bez ktorej čas nebeží, podpíše v tichu rada. Keď chýba aj jej väčšina, ciele ostanú, aké boli, a pokračuje sa po jej návrate.

### Čo ešte nie je
- Dom hlásenie zatiaľ len pripraví (`kardea_pohodlie.py sprava`). Chýba program, ktorý ho podpíše a pošle, a obrazovka súhlasu verzie 3.
- Meranie nespúšťa žiadna služba a príkaz domu ani aplikácia zoznam neukazujú. Napojenie na Home Assistanta je overené len na vymyslených
  udalostiach, na skutočnom ešte nie.
- `ciele` od uzla, `praca` a hlas o cieľoch nemá kto za domácnosť napísať. Domy zatiaľ neposielajú ani `nasadenie`.
- Vo veľkej sieti sa návrh cieľov od člena rady z iného úseku k ostatným nedostane, chýba mu doručenie. Ciele centrály dostane každý.
- Nové druhy zápisov a pole `trapenia` v súhrne patria do verzie 1. Smú, lebo sieť ešte nebeží; potom by to bola nová verzia tvaru.
- Hodnoty 8 sekúnd, 2 %, 20 domov a 200 bodov sú odhad. Prvé mesiace ukážu, či sedia.

**Čo by tento návrh vyvrátilo:** keby sa veci, ktoré ľudia v zozname označia, že ich hnevajú, nestretali s tými, čo dom napočítal sám. Potom
sa meria niečo iné než trápenie a treba zmeniť merané druhy, nie poradie.

## Cesta riešenia
1. Agent domácnosti riešenie pripraví a vyskúša. Prejde kontrolou a odíde, až keď človek schváli jeho opis aj presné zmeny.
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
**Program na ňu ešte nie je,** táto kapitola určuje, ako má fungovať. Je dobrovoľná, predvolene vypnutá, zapína sa zvlášť a vypnúť sa dá
rovnako ľahko. Keď je zapnutá, kúsky odchádzajú samy. Spustí sa až po posúdení vplyvu.
- Obsah: nastavenia, profil a pamäť asistentky, do 500 MB. Nikdy heslá, tokeny, kódy zámkov a alarmu, nahrávky, zábery ani rozhovory. Po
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
| `navrh` | `hlasovanie`: id prvého z návrhov, ktoré sa vylučujú, inak `null`; `vec`: `poznatok`, `riesenie`, `vetva`, `vydanie`, `rele`, `preukaz`, `pozastavenie`, `prevzatie`, `centrala`, `ciele`, `ucinok`; `odtlacok` veci, pri cieľoch a účinku id zápisu; `bezpecnostny`: áno alebo nie |
| `hlas` | `hlasovanie`: id návrhu, ktorý hlasovanie otvoril; `navrh`: id návrhu, o ktorom člen hlasuje; `uzavierka`: jej id pri otvorení; `hlas`: `ano`, `nie`; `dovod`: pri `ano` `null`, pri `nie` `bezpecnost`, `sukromie`, `chyba`, `zhorsenie`, `licencia`, `duplicita`, `nejasne` |
| `vetva` | `nazov`: riadok do 60, nie „Redimo Domov“; `zakladatelia`: 3 až 33 rôznych kódov; `podpisov`: 2 až počet zakladateľov; `kluc`: kľúč vydaní vetvy; `rozdiel`: text do 4 000 |
| `vymaz` | `zapis`: id; `dovod`: `autor`, `ziadost_osoby`, `osobny_udaj`, `tajomstvo`, `nevhodny_obsah`, `skodlivy_kod`, `pravo`; samotný `vymaz` sa zmazať nedá |
| `preveruje` | `zapis`: id bodu, ktorý uzol namieta |
| `vydanie` | `vetva`: id zakladajúceho zápisu, `null` pre hlavnú; `verzia`; `odtlacok` súpisu; `zmeny`: 1 až 10 riadkov do 300; `podpisy` |
| `nasadenie` | `odtlacok` súpisu vydania alebo balíka riešenia; `podarilo`: áno alebo nie; `kod`: `^[a-z0-9._-]{1,64}$`, napríklad `krok.04-ha`, alebo `null` |
| `rozhodnutie` | `vec`: id alebo odtlačok; `uzol`: kód alebo `null`; `hlasy`: 0 až 33 id; `vysledok`: `prijate`, `vratene`, `skryte`, `obnovene`, `zrusene`, `uznane`, `zamietnute`, `pozastavene`, `vylucene`; `dovod`: `null` alebo `bezpecnost`, `osobny_udaj`, `tajomstvo`, `skodlivy_kod`, `chyba`, `licencia`, `nepravdivy_popis`, `zneuzitie`, `omyl`, `pomohlo` (len s `prijate`) |
| `trapenie` | `verzia`; `polozky`: 0 až 8 presne `{druh, modul, pasmo}`, zoradené podľa `druh` a `modul`, každá dvojica raz; `druh`: `opakovany_povel`, `vratene_clovekom`, `nerozumie`, `nesplnene_zelanie`, `dlha_odpoved`, `otravne_upozornenie`, `priznany_neuspech`, `neozyva_sa`; `pasmo`: 1 až 4; celé telo tak nikdy nemá nad 1 024 bajtov |
| `ciele` | `meralo`: koľko domov meralo, od 1; `ciele`: 1 až 5 presne `{druh, modul, podiel, pasmo, splnene, dolezity}`, každá dvojica `druh` a `modul` raz; `podiel`: 1 až 10 000 desaťtisícin dnes; `splnene`: podiel, pri ktorom je cieľ splnený, menší než `podiel`; `dolezity`: áno alebo nie |
| `praca` | `druh`; `modul`; `stav`: `beriem`, `pustam`, `hotovo`; `odtlacok` balíka pri `hotovo`, inak `null` |
| `preukaz` | `preukaz`: celý preukaz |
| `zrusenie` | `pokyn`: celý pokyn `zrusenie`; `dovod`: `ukradnuty_kluc`, `strateny_kluc`, `zneuzitie`, `ziadost` |
| `uzavierka` | `cislo`; `epocha`; `den`; `predosla`: id, `null` len pri čísle 1; `vydal`: `centrala`, `rada`; `koren`; `listov`: počet listov stromu; `hodnotenie`: odtlačok; `verzia_hodnotenia`: 1 až 1 000; `hlasovania`: 0 až 50 položiek presne `{hlasovanie, navrh, vysledok, za, proti, vaha_za, vaha_proti}`, `navrh` smie byť `null`, `vysledok`: `prijate`, `odporucane`, `neprijate`, `zrusene`; `rada`: 0 až 33 rôznych kľúčov budúcej rady; `odchody`: 0 až 200 značiek od predošlej uzávierky, zvyšok nesie ďalšia; `podpisy`; `useky`: len keď sa sieť delí, pozri nižšie; `nastupca`: `{navrh, uzol, pracovny}`, len v uzávierke rady, ktorá ho práve prijala |

`id` uzávierky je odtlačok tela bez `podpisy`, preto sa pribúdaním podpisov nemení. Podpisuje sa `redimo-domov-uzavierka/v1\n` +
`canonical([číslo, id])`, takže dôkaz o dvojitom podpise nenesie obsah. Pole `rada` je zoradené, aby poradie nič neprezradilo.
V odovzdávacej uzávierke centrály sú v `hlasovania` počty nulové: `prijate` rozhodnutie rady potvrdzuje, `zrusene` ruší a položka
s `navrh` `null` nesie v `hlasovanie` id vlastného rozhodnutia centrály. Uzávierka z budúcnosti (viac než deň) počká: zmazala by
texty, ktorým lehota ešte neuplynula.

**Uzávierka siete s viacerými úsekmi** má navyše pole `useky`: `{bity, dalsie, vynechali, zrusene, vinnici}`. Sieť je rozdelená na 2^`bity` úsekov, ďalšia
uzávierka na 2^`dalsie`. `vynechali` sú úseky, ktoré dnes súhrn nemajú, `zrusene` úseky predošlej uzávierky, ktorých súhrn neplatí, a `vinnici` SHA-256
z `redimo-domov-vinnik/v1\n` + `canonical([kid, maják súhrnu])` tých, čo ich podpísali. Keď je `bity` aj `dalsie` 0, pole tam nesmie byť. Pri `bity`
nad 0 je `koren` strom zo súhrnov, `hodnotenie` je to isté, čo `koren`, a `listov` súčet denníkov zo súhrnov, za chýbajúce úseky doplnený priemerom.
`sol` je prvých 16 bajtov SHA-256 z `redimo-domov-sol-uzavierky/v1\n` + `canonical([cislo, predosla, koren])`.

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
| `nastupca` | `sig` podpisový kľúč uzla, `sig_pracovny` ponúkaný pracovný kľúč | `uzol`, `kid`, `pracovny`; odtlačok celej ponuky je `odtlacok` v návrhu s vecou `centrala` |
| `vrchol` | týždenný kľúč člena rady | `kid`, `uzavierka` posledná známa, `vyzva` od centrály, ktorá sa po spustení pýta |
| `usek-suhrn` | podpisové kľúče výboru, podpisy sú vedľa predmetu | `usek`, `bity`, `uzavierka` (číslo, do ktorej ide), `predosla` (maják), `zapisy`, `zapisov`, `bez_textu`, `cudzie`, `hodnotenia`, `uzlov`, `tabulka`, `vybor`, `hlasy`, `katalog`, `trapenia` |
| `namietka` | sieťový kľúč člena úseku | `uzol`, `kid`, `suhrn` (jeho id), `namietka`: `{strom, list, dokaz, udaj}`; pri námietke proti celému poľu sú posledné tri `null` |

**Súhrn úseku.** Jeho id je SHA-256 z podpisovaných bajtov. Polia `zapisy`, `hodnotenia` a `hlasy` sú korene stromov, `bez_textu`, `cudzie`, `vybor`,
`katalog` a `trapenia` odtlačok zoradeného zoznamu bez opakovania. `tabulka` je taký odtlačok zoznamu riadkov tabuľky hodnotenia, každý je SHA-256
z `redimo-domov-riadok/v1\n` + `canonical([časť, kľúč, hodnota])`. Po odídenom uzle ostane z riadka len ten odtlačok, preto tabuľka sedí ďalej.
Položky zoznamov:

| Zoznam | Položka | List stromu |
|---|---|---|
| `zapisy` | `[sol, uzol, číslo, id]` konca denníka | ako v uzávierke jediného úseku |
| `bez_textu` | `[id]` zápisu, ktorého text výbor nemal; ráta sa, akoby text nemal nikto | |
| `hodnotenia` | `[sol, uzol, hodnotenie, úroveň, váha, činných mesiacov, od]`, soľ je z preukazu | SHA-256 z `redimo-domov-strom-hodnotenie/v1\n` + `canonical(položka)` |
| `hlasy` | `[id, uzol, hlasovanie, navrh, uzavierka, hlas]` z posledných siedmich uzávierok | SHA-256 z `redimo-domov-strom-hlas/v1\n` + `canonical(položka)` |
| `cudzie` | `[id, uzávierka dôkazu váhy autora]`, zápis z iného úseku; okrem známky smie byť 0. Aj riešenie z katalógu, ktoré náš uzol hodnotil | |
| `vybor` | `[uzol, miesto]`, miesto je 0 až 65 535 | |
| `katalog` | `[id, miesto autora, prijate alebo odporucane, značka autora]` | |
| `trapenia` | `[druh, modul, domov, váhy starších, váhy mladých]`, váhy sú štyri súčty podľa pásma; len čo hlási aspoň päť domov. Riadok `spolu`, `dom` ráta všetky domy, ktoré merajú | |

- **Strom siete** má pre každý úsek list na jeho mieste: SHA-256 z `redimo-domov-strom-usek/v1\n` + id súhrnu (32 bajtov), pre chýbajúci
  z `redimo-domov-strom-usek/v1\nprazdny`. **Dôkaz** pre toho, kto úsek nedrží, je `{suhrn, v_useku, v_sieti}`.
- **Los** je poradie podľa SHA-256 z `redimo-domov-los/v1\n` + `canonical([maják, účel, čo])`, účel výboru je `vybor <úsek>`. **Miesto** uzla sú prvé dva
  bajty SHA-256 z `redimo-domov-usek/v1\n` + `canonical([uzol, id uzávierky])`.

- **Dôkaz o dvojitom podpise** je `{v, cislo, kluc, a, b}`, kde `a` a `b` sú `{id, sig}` dvoch rôznych uzávierok s tým istým číslom.
- **Pevné id** nahrádza `vec` alebo `zapis` tam, kde nejde o zápis: SHA-256 z `redimo-domov-oporny/v1` v rozhodnutí centrály, že uzol
  splnil podmienky Oporného, a z `redimo-domov-bez-hodnotenia/v1` v zápise `preveruje`, ktorým uzol zvolí „Bez hodnotenia“. Voľbu zruší
  `vymaz` tohto zápisu. Výsledok námietky je `rozhodnutie` `uznane` alebo `zamietnute`, kde `vec` je id namietaného bodu.
- **Tabuľka hodnotenia,** ktorej odtlačok nesie pole `hodnotenie`, obsahuje pre každý uzol zložky, úroveň, váhu a uzavreté mesiace a pre
  každý balík započítané známky a súčet známok bez kódu. Ďalšia uzávierka z nej počíta. Tabuľka úseku má navyše `cudzi`: `{uzol: [uzávierka, váha,
  úroveň]}` hodnotiteľov z iných úsekov, a `baliky`: `{odtlačok: značka autora}` ich riešení, ktoré náš uzol hodnotil. Kto úsek počíta a tabuľku nemá,
  vypýta si ju správou `zoznam` od toho, kto súhrn podpísal. V sieti, ktorá sa nedelí, si takto každý dom vypýta tabuľku poslednej uzávierky.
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
  spomedzi uzlov s hlasom. Centrála a oporné uzly sa nerátajú, majú všetko. Vo veľkej sieti je ich dvanásť spomedzi uzlov úseku.
- **Uplynuté zápisy** zmiznú aj s hlavičkou, ostane len posledná hlavička denníka. Kto denník sťahuje neskôr, medzeru prijme, len keď zápis
  pred ňou je starší než najkratšia lehota, inak čaká.
- **Zmienka o uzle:** telo, ktoré obsahuje kód iného uzla, sa pri jeho odchode zmaže celé. Telo s kódom uzla, ktorého preukaz nepoznáme,
  sa neuloží.
- **Rozdvojený denník** drží obe vetvy a uzol označia dve hlavičky s tým istým číslom. Tretia sa neprijme, na dôkaz stačia dve.
- **Koniec vlastného denníka** zisťuje uzol po každom spustení, lebo počítač obnovený zo zálohy o tom sám nevie. Potrebuje dôkaz z poslednej
  uzávierky a potvrdenky troch iných uzlov so svojou výzvou, každú s hlavičkou zápisu, ktorý uvádza. V sieti s menej než tromi ďalšími
  uzlami stačia všetky. Centrála smie písať bez toho, kým nie je prvá uzávierka. Vo veľkej sieti je dôkaz z posledného konečného súhrnu jeho úseku
  a potvrdenky dávajú len uzly, ktoré jeho denník držia.
- **Podpisovač** (`jadro/siet/podpisovac.py`) pozná používateľa na druhej strane soketu od systému: služba siete len žiada o podpis,
  schvaľovať smie iba aplikácia domácnosti. Schválenie platí pre jeden zápis. Uzávierky a súhrny úseku podpisuje len po číslo, po ktoré to človek
  dovolil, a na jedno číslo jediný.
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
| `uzavierky` | `od`: moja posledná, pri inej reťazi posledná spoločná | `veci`, najviac 100 |
| `preukazy` | `uzly` | `uzly`: `{uzol: {preukazy, zrusenia}}` |
| `idcka` | `denniky`: `{uzol: [moje číslo, odtlačok, koľko id už mám]}` | `denniky`: `{uzol: [id]}`, prázdne znamená koniec |
| `zapisy` | `ids` | `zapisy`: `[hlavička, telo alebo null]`, telo len pri dôležitom druhu; `nemam` |
| `tela` | `ids`; `dolezite`: áno alebo nie | `tela`: `{id: telo}`; `nemam` |
| `tepy` | `mam`: `{uzol: [uzávierka, čas]}` | `veci`: novšie, tep centrály prvý |
| `listy` | `uzavierka`; `od`: poradie | `listy`: štvorice `[sol, uzol, číslo, id]`; `spolu` |
| `balik` | `odtlacok`; `od`: bajt | `velkost`, 0 keď ho nemá; `kusok`: base64 najviac 64 KiB |
| `potvrdenky` | `baliky` | `veci`: „mám“ k denníku pýtajúceho a k balíkom |
| `koniec` | `vyzva` | `potvrdenka` s výzvou, `hlavicka` posledného zápisu, `dokaz` z poslednej uzávierky |
| `rada` | `vyzva` centrály po spustení, inak `null`; pýta sa len ona | `vrchol` podpísaný týždenným kľúčom člena rady a `clenstvo` s jeho kľúčom na ďalší týždeň, inak `null` |
| `schranka` | `cisla` častí schránky rady (16, podľa prvého znaku odtlačku), prázdne len porovnáva; `mam`: krátke odtlačky | `casti`: 16 odtlačkov, alebo `veci`: `{druh, udaj}`; komu nepatrí, dostane oboje prázdne |
| `obrat` | `cislo` od 0; `odpoved` na predošlú žiadosť, prvá `null` | `ziadost` druhej strany, `null` na konci |
| `doklad_odchodu` | `preukaz`: vlastný, `od`: číslo poslednej uzávierky, žiadosť má `v` 3 | `veci`: iba pre držiteľa preukazu so značkou odchodu. Dávka uzávierok najviac po vlastný odchod, po overení nadväznosti a podpisov. Starší sused odpovie `verzia`. |
| `odisiel` | `preukaz`: vlastný; posiela sa s `v` 2, starší program preto odpovie `verzia` a nikoho nepotrestá | `pokyn` o odchode so značkou toho preukazu, keď ho pýtajúci drží sieťovým kľúčom, inak `null`; odpovedá sa aj neznámemu |

Vo veľkej sieti pribudnú tieto správy, `usek` v nich je `[úsek, bity]`. Malá sieť ich nepoužíva a jej správy sa nezmenili.

| `t` | Žiadosť | Odpoveď |
|---|---|---|
| `usek` | `drzi`: úseky, ktoré držím | `drzi`; `uzavierka`; odtlačky `poverenia`, `odchody` (len tie s pokynom), `katalog` a `suhrny` pýtajúceho úsekov |
| `rozsahy` | `usek`, `null` pre katalóg; `sol` rozhovoru; `predpony`: 1 až 64 | `rozsahy`: `{predpona, odtlacky, uzly}`: do 16 uzlov ich vymenuje so stavom, inak 16 odtlačkov o znak dlhších predpôn |
| `cudzie` | `usek`; `uzly`, prázdne znamená „čo máš pre môj úsek“; `po`: id alebo `null` | `zapisy`: `[id, autor, uzávierka dôkazu jeho váhy, uzávierka súhrnu, v ktorom už je, alebo 0, uzol, ktorého sa týka, alebo null]`; `dalej`: posledné id, `null` na konci |
| `vahy` | `uzly`, najviac 40 | `uzly`: `{uzol: {preukazy, zrusenia, vaha}}`, `vaha` je `[položka hodnotenia, dôkaz]` alebo `null` |
| `suhrny` | `usek`; `od`: číslo uzávierky | `veci`: `{suhrn, podpisy, cesta, namietky}`; pri návrhu je `cesta` `null` |
| `zoznam` | `suhrn`: id súhrnu alebo poslednej spoločnej uzávierky; `strom`: pole súhrnu; `od`: poradie | `polozky`; `spolu`. Tabuľka ide po riadkoch `[časť, kľúč, hodnota]` |
| `katalog` | `usek`; `od`: poradie | `suhrn` a `cesta` posledného konečného; `polozky`; `spolu` |
| `polozky` | `ids` | `zapisy`: `[hlavička, telo]`; `nemam` |
| `kontakty` | `usek` | `veci`: preukazy najviac ôsmich členov úseku |

- **Poradie:** `ahoj`, pri zhode odtlačkov koniec. Inak `prehlad`, odchody, poverenia, uzávierky, preukazy, hlavičky, texty dôležitých druhov,
  tepy a až potom ostatné texty a balíky. Dôležité druhy sú `uzavierka`, `preukaz`, `zrusenie`, `vymaz`, `hlas`, `navrh`, `rozhodnutie`
  a `preveruje`. Potom sa úlohy otočia správou `obrat`. Stačí teda, že sa dovolá jeden: domácnosť centrále, nie naopak.
- **Priečinok** uzla je prvý bajt SHA-256 z jeho kódu, zvyšok po delení 64. Odtlačok priečinka je z `{preukazy, denniky}`, ako sú v súhrne skladu.
- **Poradie vo veľkej sieti:** `ahoj`, potom `usek` namiesto `prehlad`, odchody, poverenia, uzávierky, súhrny so zoznamami a katalóg. So susedom z toho istého
  úseku nasledujú rozsahy a z nich preukazy, hlavičky a cudzie zápisy uzlov, ktoré sa líšia. Od suseda z iného úseku len zápisy pre ten môj a kontakty.
  Kto po delení ešte drží starý úsek, porovná s druhým len jeho polovicu. `odtlacok` v odpovedi `ahoj` je preto počítaný pre toho, kto sa pýta.
- **Rozsahy:** uzly sú zoradené podľa SHA-256 z kódu, predpona sú jeho prvé znaky. Stav uzla je trikrát osem znakov SHA-256 zo soli rozhovoru a z odtlačku
  jeho preukazov, denníka a cudzích zápisov o ňom, odtlačok rozsahu dvanásť znakov z kódov a stavov. Soľ volí pýtajúci, inak by si autor vedel
  pripraviť dva denníky s rovnakým krátkym odtlačkom. Desať rozdielov medzi 2 000 uzlami stojí menej než 10 kB. V katalógu sú menom `úsek/bity`.
- **Zápis pre iný úsek** ide v odpovedi `zapisy` hneď s telom, bez neho by tam nevedeli, koho sa týka. Zmazaný sa prijme bez neho, ale len spolu
  s výmazom. Doručuje ho autor a sedem uzávierok aj ostatní z jeho úseku, keby zhasol.
- **Dávky:** odpoveď sa uzavrie po 128 KiB, aspoň jednu položku má vždy, zvyšok si pýtajúci vyžiada znova.
- **Kontrola:** pýtajúci prijme len to, čo si vyžiadal. Zápisy, preukazy a pokyny overí sklad, reťaz uzávierok `uzavierka.py` ešte predtým,
  než sa uloží: podvrhnutá uzávierka by vedela zmazať domácnosti. Balík platí, až keď sedí jeho odtlačok. Keď ho skladali dvaja susedia
  a nesedí, začne sa znova s každým zvlášť, aby sa ukázalo, kto klame.
- **Komu sa odpovedá:** uzlu s platným preukazom, ktorého sieťový kľúč overilo spojenie. Ostatní dostanú `neznamy`. Preukaz neznámeho sa overí
  najviac 60-krát za 10 minút, za všetkých spolu.
- **Nezmysel a priveľa:** nesprávny tvar, nesediaci podpis zápisu či uzávierky, vec, ktorú si nikto nevyžiadal, a viac než 1 200 správ za
  10 minút. Taký sused je umlčaný na 10 minút, po druhý raz do týždňa na hodinu, ďalej na 24 hodín. Rozdielny stav (iné poradie, rozdvojený
  denník, prekročený limit) nezmysel nie je.
- **Slušné odmietnutie** je `nie` s poľom `dovod`: `neznamy`, `neskor`, `strop`, `verzia`, `usek`. `usek` dostane, kto sa pýta na koniec denníka uzla,
  ktorý ho nedrží: nula by ho pomýlila. `neskor` pri `tela`, `balik` a `polozky` posiela uzol po štarte
  a po 24 hodinách bez výmeny, kým sám nestiahne výmazy. Zmazaný text preto od neho nikto nedostane.
- **Inú reťaz uzávierok** uzol porovná so svojou a prejde na víťaznú, zápisy si vymieňa ďalej. Nerozhodnutú nahlási v stave a nič nemení
  (kapitola Program člena rady). Uzávierky rady, ktoré vyvracia podpísaný `tep` centrály, neprijme, kým na ne nenadviaže ona sama.
- **Prenos:** 200 MB denne v oboch smeroch. Z toho 25 MB na každé relé minie knižnica sama: drží spojenie a každú minútu meria odozvu
  (zmerané 25. 12. 2026, 17 kB za minútu). Pri výmene sa ráta aj pätina navyše na réžiu. Bežné texty a balíky najviac štyri pätiny, z toho žiadosti
  iných najviac polovica, jeden sused najviac štvrtinu dňa. Zvyšok je pre dôležité veci. **Miesto:** od štyroch pätín z 2 GB sa sťahujú už
  len dôležité veci a hlavičky, pri plnom len odchody, poverenia, uzávierky a tepy.
- Text, ktorý sused nemal, sa od neho pýta znova po hodine. Balík z posledného roka chce každý, starší len jeho držiteľ, vo veľkej sieti vždy len držiteľ.

### Domáca skupina presne
Ovláda sa príkazom `bin/domov skupina`: `stav [dom]`, `zaloz`, `pridaj [--kod]`, `odid`, `vypni` a `zapni <položka>`, `zaloha`,
`vydaj-zalohu <dom>`, `obnov [dokonci]`, `ulohy [číslo]`, `vezmi <číslo>`, `napis <číslo>|nova|navrh|verejne`,
`hotovo <číslo>`. Zmenu skupiny vždy potvrdí správca v telefóne, príkaz ju len navrhne.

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
| `spolupraca` | agenti domov | hneď | 35 KiB | 5 000 | 400 dní |
| `vety`, `kalendar` | tvar je určený, zdroj v dome ešte nie je | | | | |

- **Vlastné a cudzie** sú v rôznych tabuľkách. Kópia sa číta len cez `kopie()`, vždy nesie dom a vek a zapísať sa do nej nedá.
- **Raz a s pôvodným časom:** záznam má rastúce číslo a každý dom má poznačené, čo už potvrdil. Po výpadku dostane len to, čo mu chýba.
- **Heslo alebo kľúč** v hociktorom poli, aj v nastavení modulu, zadrží celý záznam. `stav` povie, ktorá položka neodišla a prečo.
- **Služobný záznam** `dom` (názov, údržba, či vie obslúžiť hlas) ide vždy. Bez neho by stráž hlásila plané poplachy.

**Tri druhy šifrovania** rozlišuje prvý bajt správy, šifra je ChaCha20-Poly1305 viazaná na odosielateľa a príjemcu:

| Bajt | Kľúč | Na čo |
|---|---|---|
| `01` | kľúč skupiny | záznamy, oznamy, povely, zálohy |
| `02` | spoločný kľúč dvoch uzlov (X25519 z ich kľúčov spojenia skupiny, HKDF-SHA256) | listiny, súhlasy a odovzdanie kľúča skupiny |
| `03` | z kódu cez scrypt (n = 16 384, r = 8, p = 1) | prvé spojenie nového domu a stiahnutie zálohy |

Správy kľúčom skupiny: `zaznam`, `oznam`, `oznam_vysledok`, `povel`, `povel_vysledok`, `kusok`, `drzim`, `vyzva`, `dokaz`. Polia sú
v `TVARY_SPRAV`, neplatná správa sa zahodí. Pred odoslaním aj po prijatí rozhoduje `smie_vymenit()`.

- **Pridanie domu.** Kód vydá dom, ktorý je v skupine najdlhšie. Má tvar `XXXX-XXXX-XXXX`: štyri znaky nájdu uzol, osem je tajných. Platí
  10 minút, na jeden raz a najviac päť pokusov. QR nesie celý verejný kľúč spojenia skupiny. Krátky kód vyžaduje pôvodnú adresu v sieti. Kód len spojí dva uzly a sám nič neotvorí. Potom do dňa potvrdí správca
  nového domu súhlas a správca pozývajúceho domu prijatie. Oba domy ukážu rovnaké šesťmiestne kontrolné číslo.
- **Odchod.** Zloženie sa zmení, preto starý kľúč hneď neplatí a zostávajúce domy si odovzdajú nový. Kópie sa zmažú hneď, keď sa dom
  o odchode dozvie, zašifrovaná záloha deň pred koncom 30-dňovej lehoty, aby sa ešte dala použiť.
- **Stráž.** Dom mlčí po piatich minútach. Hlási to jeden, najdlhšie zapojený z tých, čo žijú. Keď mlčia všetky ostatné, dom ohlási len svoj
  výpadok. V skupine s dvoma domami sa nedá spoznať, kde je chyba, a oznam to prizná. Po reštarte alebo spánku sa ticho ráta odznova.
  Aktualizácia a návrat ohlásia údržbu na 60 minút, najviac sa dá 120.
- **Oznam,** ktorý dom nevie doručiť, skúsi postupne cez iné domy. Platí deň. Keď sa stratí potvrdenie, môže prísť aj dvakrát.
- **Povel** nesie človeka, odkiaľ prišiel (`telefon`, `hlas`, `agent`), službu, cieľ a čas. Platí dve minúty, výpadok ho teda neodloží na neskôr.
  Citlivý povel a každé zariadenie, ktoré cieľový dom nepozná, čaká 10 minút na potvrdenie v telefóne. Poslať povel ani potvrdiť ten
  čakajúci sa zatiaľ nemá čím, preto sa po 10 minútach nevykonaný zahodí. Agent smie len `modul.oprav`
  a `modul.aktualizuj`, tie sa zatiaľ len posúdia a dom odpovie, že ich nevykonáva.
- **Záloha** (najviac 64 MB, kúsky po 28 KiB) je v dvoch ďalších domoch v kruhu. Dom, ktorý deň mlčí, nahradí ďalší. Držiteľ ju
  po prijatí overí odtlačkom a raz za sedem dní dokáže náhodným kúskom, že ju má. Poškodenú dostane znova. Postup je v [ZALOHY.md](ZALOHY.md).
- **Prenos** skupiny je najviac 500 MB denne. Poplach, oznam a povel idú hneď, ostatné pri pravidelnej výmene.

### Spoločný vývoj
Každý dom píše do položky `spolupraca` len svoje záznamy (`TVARY` v `spolupraca.py`) a zoznam si z nich poskladá sám, v každom dome rovnako.
Postup pre agenta je v [NAVOD-AGENT.md](NAVOD-AGENT.md), časť Práca s ostatnými domami.

- **Úloha.** Rovnaká porucha, teda aspoň polovica spoločných slov a ten istý modul, je jeden záznam s viacerými domami. Prevzatie platí štyri hodiny
  a dá sa predĺžiť. Keď si dva domy vezmú úlohu naraz, platí skoršie prevzatie, pri zhode menšie číslo domu.
- **Oprava** je úprava modulu z vydania v `/opt/kardea/doplnky/<modul>/`. Posiela sa len rozdiel, prijímajúci dom ju poskladá a overí odtlačkom.
  `doplnok.json` nesie `zaklad`, odtlačok modulu vydania, a `treba`, roly, bez ktorých oprava nemá zmysel. Keď vydanie modul zmení, úprava
  sa prestane používať a platí vydanie. Jej šablóny aj program na zvuk bežia oddelene ako šablóny vetvy. Poradie s vetvou je
  v [MODULY.md](MODULY.md), Úprava modulu jadra.
- **Cesta opravy.** Najprv beží 24 hodín v dome, ktorý ju urobil, a jeho hodinový beh kontroluje krok `09-moduly`. Rovnaký deň si od
  chvíle, keď ju dostal, počíta aj každý ďalší dom podľa vlastných hodín, časom z cudzieho domu neverí. Potom ju ostatné nasadia tým istým
  hodinovým behom ako vydania (`rd/aktualizacia.py`): snímka, nasadenie, kontrola všetkých hotových krokov, pri chybe návrat. Platia rovnaké voľby
  ako pri funkčných vydaniach, teda okno, odklad, vypnutie aj pokoj v dome. Verziu, ktorá v dome neprešla, už znova neskúša.
  Kým je zapnutá vetva, dom žiadnu opravu nenasadí a jeho vlastnej sa skúšobný deň začne až po návrate na hlavnú verziu.
- **Preskočí ju** dom, ktorý modul nemá zapnutý, nemá potrebné zariadenie, má iné vydanie modulu alebo má na ňom vlastnú úpravu.
- **Bez správcu** ide ďalej len to, čo je tu vymenované. Každý dom to posúdi sám z obsahu opravy, nie z tvrdenia odosielateľa. Modul
  musí byť do písmena rovnaký ako vo vydaní, iný smie mať len komentár, `NAVOD.md` a toto:

  | Modul | Čo sa smie zmeniť |
  |---|---|
  | `hudba`, `tv`, `budik` | nič ďalšie; hudba a televízor čakajú, kým dohovorí poplach, a podľa budíka začína kúriť kúrenie |

- Zmeny svetiel, filmov, odkazov aj učenia vždy čakajú na správcu. Platí to aj pre čas a jas svetiel.
- **Čo dom povie alebo napíše,** cudzia oprava bez správcu nikdy nezmení, ani jedno slovo. Aj svetlá by vedeli povedať „Poplach je vypnutý“.
  Platí to pre každý modul a akýkoľvek zápis: vetu pod iným kľúčom, s kotvou, z premennej aj poskladanú zo šablóny. Ani správa o prevzatej
  oprave neopakuje jej názov, povie len to, čo oprava podľa tohto domu mení.
- **Áno správcu** treba na všetko ostatné, aj keď to vyzerá nevinne: na každý nový alebo zmenený povel vrátane vlastného skriptu a
  hlásenia, na podmienku, spúšťač, udalosť, pomocníka, scénu, skupinu, šablónu, meno, vetu, na ktorú dom počúva, `modul.json`, program
  a každý iný modul. Zoznam dovolených povelov by nestačil. Vlastný skript modulu prepne čokoľvek, čo dostane v premennej, pomocník iného
  modulu pustí vodu, nový snímač druhu „voda“ spustí poplach a veta „viem o tom“ v inom module by ho nechala znieť.
  Správca podpíše v telefóne odtlačok presnej verzie, raz pre všetky domy, ktoré spravuje. Iná verzia potrebuje nové áno. Kým aplikácia
  Domov túto obrazovku nemá, taká oprava čaká.
- **Čo správca vidí.** Dom, v ktorom potvrdzuje, opravu poskladá, overí jej odtlačok a sám povie, čo mení. Starý text z vydania a nový text
  z opravy sú vedľa seba, celé a doslova: najprv vety, potom časy. Miesto, ktoré vo vete doplní šablóna, je v nej ako „…“. Keď oprava mení aj
  niečo iné, sú tam všetky zmenené riadky. Neviditeľné znaky sú vypísané číslom. Názov opravy ani dôvody od jej autora správca nevidí.
- **Keď dom opravu posúdiť nevie,** potvrdiť sa v ňom nedá a povie prečo: modul nemá, má jeho iné vydanie, oprava sa ešte sťahuje, jej súbory
  nesedia s odtlačkom alebo je pridlhá na prečítanie (spolu s vydaním viac než 8 000 riadkov).
- **Kontrola pri nasadení.** Oprava, ktorú správca nepotvrdil, má vedľa seba značku s odtlačkom, `/opt/kardea/doplnky/.<modul>.z-domu`. Kým
  jej súbory sedia, `kardea_moduly.py` pri každom nasadení porovná hotový balík s hlavnou verziou. Keď v ňom je iný povel, spúšťač,
  podmienka, meno alebo veta, platí hlavná verzia, aj keby to odkryla až zmena profilu. Vlastnej úpravy domácnosti sa to netýka. Strážca povelov
  z vetvy sa tu nepoužíva: povely sú tie isté ako v hlavnej verzii, strážca by prestal ovládať svetlá, ktoré človek neponúkol hlasu, a moduly
  `hudba` a `tv` by nepustil vôbec.
- **Návrh** vety, poučenia alebo nastavenia sa ostatným len ponúkne aj s dôvodom. Nastavenie si agent môže vziať na skúšku, keď ho človeku
  ponúka niektorý modul z tabuľky: doterajšia hodnota sa odloží a po dni bez potvrdenia, že pomohlo, sa vráti. Čo medzitým zmenil človek,
  ostane.
- **Denný súhrn** pošle po 18:00 jeden dom, najviac desať viet. Keď sa nič nestalo, nepríde.
- **Do verejnej siete** zo skupiny nič neodíde samo. `napis verejne` príspevok skontroluje na údaje domov a len ho odloží.

### Spojenie
- **Označenie rozhovoru** (ALPN) je `redimo-domov/siet/1`, pre domácu skupinu `redimo-domov/skupina/1`. Na prúde ide pred každou správou jej dĺžka,
  4 bajty od najvyššieho. Dĺžka 0 je mlčanie, potom sa spojenie zavrie. Cesta sa hľadá najviac 20 sekúnd, odpoveď sa čaká 30.
- **Cesty** sa skúšajú všetky naraz, každé relé je samostatná cesta. Kde sa rozhovor pretrhol, tá je pre toho suseda hodinu až posledná možnosť.
  Relé, ktoré zahadzuje len niečo, tak výmenu spomalí, ale nezastaví.
- **HTTPS centrály** je `POST /siet/v1/vymena` s telom jednej správy, odpoveď 200 je správa, iná je mlčanie. Hlavičky `Redimo-Kluc` (sieťový
  kľúč), `Redimo-Cas` a `Redimo-Podpis`: podpis `redimo-domov-https/v1\n` + `canonical({v, kluc, pre, cas, sha256})`, kde `pre` je sieťový kľúč
  centrály a `sha256` odtlačok tela. Čas sa smie líšiť najviac o 5 minút. Presmerovanie ani proxy sa nepoužije.
- **Prihlásenie na relé** podpisuje uzol tak, že podpis platí len pre adresu tohto relé (protokol relé verzia 3, iroh-relay od 1.6). Na starší sa
  nepripojí: nepoctivé relé by sa inak mohlo na inom vydávať za dom a jeho spojenia prijímať.
- **Zoznam relé** je `{v, seria, centrala, rele, kid, sig}`, `rele` má položky `{adresa, prevadzkuje}` a `prevadzkuje` je `redimo`, `zmluva` alebo
  `dobrovolnik`. Podpis `redimo-domov-rele/v1\n` dáva pracovný kľúč centrály. Vydanie ho nesie v `instalacia/siet.json` spolu s hlavným kľúčom,
  povereniami a preukazom centrály. Bez platného zoznamu sa uzol nespojí s nikým. Ďalší zoznam má s predošlým aspoň dve spoločné relé, inak by sa
  domy na starom a novom vydaní nestretli. Kľúče skúšobnej centrály (`uzol-skbsnskbsn` v poverení) nesie len skúšobné vydanie a dom ich mimo
  skúšobného počítača odmietne.
- **Domáca skupina** má na tom istom spojení vlastný rozhovor (`Skupina` v `spojenie.py`): vlastný kľúč, vlastný strop a front, v ktorom ide
  poplach prvý a hneď. Správa je zašifrovaná ChaCha20-Poly1305 a viazaná na označenie, odosielateľa a príjemcu. Čo sa nepotvrdilo, pošle sa
  znova, príjemca to spracuje raz. Obsah určuje skupina. V denníku, v odpovediach siete ani v jej stave po nej niet stopy a cudzí
  uzol dostane rovnaké mlčanie, či tu skupina je, alebo nie.
- **Služba** `redimo-domov-siet.service` beží ako používateľ `redimo-siet`, v databáze vidí len tabuľky `siet_*`. Pravidlá nftables ju pustia len na port
  53 prekladača mien a port 443 centrály a relé, a to len na verejnej adrese. Vo vnútornej sieti pustia len skúšobnú centrálu na skúšobnom
  počítači. Bez pravidiel sa služba nespustí. Knižnica `iroh` sa inštaluje len z `instalacia/mozog/iroh.lock` s odtlačkami.
- **Skupina má vlastný proces** `redimo-domov-skupina.service` s vlastným používateľom, tabuľkami a tajomstvom. Vznikne až pri založení skupiny, vstupe do
  nej alebo obnove a po odchode zmizne. Služba siete jej správy len prenáša zašifrované cez miestnu zásuvku (`jadro/siet/most.py`), obsah nevidí. Sieťový
  kľúč však majú obe: kto by službu siete celkom ovládol, vedel by sa v skupine vydávať za tento dom. Oddelí to až druhý kľúč v listinách.
- **Dom, ktorý bol 28 dní ticho,** dostane pri návrate všetko znova. Kto má sieť vypnutú, údaje ostatných domov po 29 dňoch zmaže.

### Zápis domu
Program je `jadro/siet/pero.py`, jeho príkazy volá `bin/domov siet`.

1. `napis` skontroluje tvar, osobné údaje, tajomstvá a mená z profilu domu a zápis odloží (`siet_navrhy`, znenie v `siet_navrhy_obsah`). Nikam
   nejde. Balík riešenia rozbalí oddelený proces Gitu domu (`kardea_git.py skontroluj`) a jeho obsah prejde tou istou kontrolou. Obrázok ani
   iný súbor, ktorý sa prečítať nedá, neprejde. Dom bez pripraveného Gitu domu riešenie neodošle. Že balík sedí s odtlačkom a veľkosťou
   v znení, sa overí znova pri schválení a tesne pred podpisom.
2. `posli` spustí človek vo svojom termináli. Najprv uvidí celé znenie, pri riešení aj zoznam súborov a presné zmeny, až potom sa ho príkaz
   spýta. Schváli sa len znenie s odtlačkom, ktorý mal pred očami, a kontrola sa zopakuje s dnešným profilom. Číslo zahodeného zápisu už iný
   nedostane. Program s právami správcu vie terminál predstierať, tomu zabráni až potvrdenie v telefóne.
   Podpisovač `redimo-domov-siet-pero.service` má vlastného používateľa, jediný pozná podpisový kľúč a nemá sieť. Schvaľovať smie len správca
   stroja, žiadať o podpis len služba siete. Znenie, ktoré čaká, tá služba prečíta, ale zmeniť ho nemá právo.
3. Služba siete si schválený zápis všimne do desiatich sekúnd, dá mu číslo v denníku, vypýta si podpis, uloží ho a hneď si vymení zápisy so
   susedmi. Zmenené znenie podpisovač odmietne a dôvod ukáže `odide`.
4. **Koniec denníka** si služba hneď po štarte overí u troch iných uzlov, v menšej sieti u všetkých. Kým neodpovedia, vlastný zápis počká.
   Netreba to po reštarte samotnej služby (záznam v `/run`) ani štvrť hodiny po riadnom vypnutí počítača (pečať, ktorá platí raz). Ani jedno
   obnovu zo zálohy neprežije, preto sa po nej denník nerozdvojí. Po výpadku prúdu sa pýta vždy, a znova aj vtedy, keď sa zo zálohy
   vrátila len databáza a služba pritom bežala. Podpisovač o obnove sám nevie, o podpis ho preto služba žiada až po tejto dohode.
5. Znenie z `siet_navrhy_obsah` zmizne, až keď odoslaný zápis aj s balíkom potvrdí iný dom, potom ostane len v denníku. Kým zápis nemá
   nijaký iný dom, výmena sa opakuje po dvoch minútach.

Všetky služby domu píšu do spoločnej databázy po jednej (`GET_LOCK`). MariaDB od verzie 11.6 inak transakciu, ktorej iný proces zmenil riadok,
ukončí chybou.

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

## Čo ešte nie je určené
- Kde bude záložná centrála a dve relé. Určí sa pred spustením siete.

### Návrat pri hodnoteniach domov

Iba zápis `dovera` má hlavičku verzie 2. Uzol s verziou 2026.12.8 alebo .9 ju môže preniesť bez
vyhodnotenia obsahu. Novšia verzia vyhodnotí až overené telo. Úroveň sa týka domu, neobsahuje text ani číslo člena.
Čakajúce hodnotenia majú samostatný stav `dovera2` v schéme 014, ktorý starý odosielateľ nevyberie.
Pri návrate samotných programov zostávajú v databáze. Starší výpis nerozpozná tento stav a nie je dokladom podpisu.
Pred návratom zastavte vytváranie hodnotení a nechajte dokončiť rozpracovaný zápis pôvodnému podpisovaču.
Ak po prerušení nie je jasné, či už bolo pridelené číslo podpísané, najprv zosúlaďte jeho záznam s denníkom.
Nevydávajte na ňom inú správu. Pri odchode domu sa jeho čakajúce hodnotenia zrušia.
