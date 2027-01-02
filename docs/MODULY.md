# Moduly

Modul je jedna schopnosť domácnosti, napríklad budík alebo kúrenie. Domácnosť si zapne, čo chce. Vypnutý modul v Home
Assistante nič nenechá. Tento popis platí pre každého, kto modul píše alebo upravuje, aj pre agenta domácnosti.

## Z čoho sa modul skladá
Priečinok `jadro/moduly/<id>/`, `<id>` je zo zoznamu modulov v [PROFIL.md](PROFIL.md):

| Súbor | Obsah |
|---|---|
| `modul.json` | názov, čo modul potrebuje, čo si človek nastaví, čo smie použiť AI |
| `balicek.yaml.tpl` | balík pre Home Assistant: pomocníci, automatizácie, skripty |
| `vety.yaml.tpl` | slovenské vety a odpovede; nepovinné |
| `vzorky.json` | vety na skúšku a čo sa má stať |
| `<program>.py` | vyrobí zvuk uvedený v `zvuky`; nepovinné |
| `NAVOD.md` | jedna strana pre človeka: čo to robí, čo povedať, čo nastaviť, ako to vypnúť |

```json
{
  "id": "budik",
  "nazov": "Budík",
  "popis": "Zobudí vás svetlom a zvukom, aj keď nejde internet.",
  "zavisi": ["hlas"],
  "roly": [
    {"rola": "budik.reproduktor", "domena": "media_player", "povinna": true, "viac": false,
     "otazka": "Ktorý reproduktor má budiť?"}
  ],
  "nastavenia": [
    {"entita": "input_datetime.redimo_domov_budik_cas", "predvolene": "07:00:00"}
  ],
  "pre_ai": ["script.redimo_domov_budik_nastav"],
  "zvuky": [{"subor": "budik.wav", "program": "vytvor_melodiu.py"}]
}
```
- `roly`: zariadenia, ktoré modul potrebuje, z `roly.json` domácnosti. Nepovinné pole `nove` opisuje časť Nové zariadenie. Keď
  povinná rola chýba, modul sa nezapne a človek dostane otázku z poľa `otazka`. Modul, ktorý už bežal, ostane dovtedy, ako bol.
  `domena` je jedna alebo zoznam. Rola `svetla.pohyb_{miestnost}` platí pre každú miestnosť zvlášť a nemôže byť povinná.
- `nastavenia`: pomocníci, ktorých človek vidí na stránke Domov, v poradí, v akom ich má vidieť. Predvolená hodnota sa
  nastaví raz, potom ju mení len človek. Aktualizácia ani reštart ju neprepíšu. Po vypnutí a novom zapnutí modulu sa
  začína odznova. Nastavenie, ktoré balík pre túto domácnosť nevytvorí, sa vynechá. Keď do modulu pribudne prepínač, ktorým by
  dom začal robiť niečo nové, patrí k nemu `"len_novy_dom": true`: zapne sa sám len tam, kde modul ešte nebežal. Pri výbere
  z možností tam ostane prvá, má to byť doterajšie správanie.
- `pre_ai`: skripty, ktoré smie použiť rozhovor. Každý má `description` a pri každom poli popis po slovensky. Hlasu sa
  ponúkne raz; keď ho človek z ponuky stiahne, program ho nevráti. Ani skript, ani to, čo spúšťa, nesmie volať zámok,
  bránu, alarm, sirénu, kameru, uzáver, ohrev, scénu, automatizáciu ani príkaz mimo Home Assistanta, inak sa modul
  nenasadí. Jediná výnimka je pamäť domácnosti, `rest_command.redimo_domov_pamat`. Pri nasadení dostane strážca presný
  zoznam `pre_ai` zapnutých modulov s odtlačkom ich obsahu aj všetkého, čo spúšťajú
  (`packages/redimo_domov_straz_skripty.yaml`). Povolí len skript zo zoznamu, ktorého skutočný obsah odtlačku zodpovedá.
  Zmenený, premenovaný alebo cudzí skript posúdi ako každý iný. Premennú, ktorá nie je medzi poliami skriptu, od AI neprijme.
- Tú istú rolu môže mať viac modulov, človek ju vyplní raz. Otázka a domény sú potom všade rovnaké, napríklad
  `dom.nehlasit`: čo smie ostať otvorené alebo zapnuté a človek o tom nechce počuť. Dohľad také zariadenie vynechá všade, aj pri
  batériách, výpadkoch a spotrebe.
- `zvuky`: vlastné zvuky modulu, nepovinné pole. Zvuk sa do repozitára nedáva, `program` z priečinka modulu ho vyrobí na
  stroji `mozog` pri každej kontrole aj nasadení. Spustí sa ako `python3 -I <program> <cieľ.wav>`, smie použiť len
  štandardnú knižnicu, má na to minútu a musí dať vždy rovnaký súbor, inak by sa zvuk stále prepisoval. `subor` má tvar
  `[a-z0-9_-]+\.wav`, nemá ho iný modul a výsledok je WAV do 1 MB. V balíku sa prehráva ako
  `media-source://media_source/local/redimo_domov/<subor>`. Modul musí mať náhradu, keď sa zvuk neprehrá.

Neznáme alebo chýbajúce povinné pole v `modul.json` je chyba a nenasadí sa nič.

## Šablóny
Vypĺňajú sa z profilu, keď sa modul nasadzuje. Oddeľovače sú `[[ ]]`, `[% %]` a `[# #]`, takže šablóny Home Assistanta
`{{ }}` a `{% %}` prejdú bez zmeny.

| Meno | Čo je |
|---|---|
| `profil` | načítaný profil domácnosti, pozri PROFIL.md |
| `rola("budik.reproduktor")` | entita alebo `none` |
| `roly("dvere.vchod")` | zoznam entít, aj prázdny |
| `modul("kurenie")` | je modul zapnutý a naozaj sa nasadzuje |
| `suhlas("pocasie")` | dovolil to človek? Nový tok údajov, poskytovateľ AI, kamera, mikrofón, zámok alebo rozpoznávanie osôb v module, ktorý už domácnosti majú, sa zapne len s ním; otázku nesie `ZMENY.md` ([VYDAVANIE.md](VYDAVANIE.md)) |
| `hlas` | hlas asistentky: `entita`, `jazyk`, `volby`, náhradný `miestny`, `miestny_jazyk`, `ponuka`, mená prirodzených hlasov, z ktorých sa smie vyberať, `prizvuk`, keď žiaden nie je slovenský, a `rozhovor`, či má dom účet AI; potrebujú ho len moduly `hlas` a `otazky` |
| `token_pamate` | token služby pamäte na stroji `mozog`; dostane ho len šablóna modulu `pamat`, jeho úprava iba miesto, kam ho doplní program |
| `| y` | hodnota bezpečne vložená do YAML; každý text z profilu ide cez tento filter |
| `| slova` | len písmená, číslice a medzery z textu, aby sa dal použiť vo vete; po ňom ešte `| y` |
| `| kod` | krátka značka z id miestnosti alebo osoby, nemení sa, kým sa nezmení id |
| `| pady` | oslovenie v pádoch: `koho` („zobuď Janu“) a `tvary`, všetky, ktoré dom pozná |

- V šablóne nie je žiadna konkrétna entita, meno ani adresa. Keď niečo domácnosť nemá, časť sa vynechá.
- Filter `y` píše hodnotu aj s úvodzovkami. V šablóne `{{ }}` ho preto používaj len v texte, ktorý začína `>-`. Bez
  filtra prejde len číslo, id a entita, iný text je chyba. Rola, ktorá nie je v `modul.json`, je tiež chyba.
- Všetko, čo modul vytvorí, má meno `redimo_domov_<id>…`, `unique_id` alebo `id` rovnako a slovenský názov. Modul
  `hlas` je spoločný základ, jeho veci sa volajú len `redimo_domov_…`. Modul `kamery` smie použiť aj `redimo_domov_vonku…`:
  skript so slovom „kamery“ v mene sa hlasu neponúkne, hoci odpovedá len vetou.
- Balík smie mať pomocníkov (`input_…`, `counter`, `timer`, `schedule`), `script`, `automation`, `scene`, `template`,
  `mqtt`, `sensor` a podobné entity, `rest_command` a odpovede na vety v `intent_script`. Iné časti program odmietne.
- Zoznam úloh (`todo`) balík založiť nevie. Modulu ho pripraví `kardea_ha_pripomienky.py`, pre `nakup` ho spúšťa krok `09-moduly`.
- Cudzie automatizácie, skripty ani pomocníkov modul nemení.

## Čo už je pripravené v module `hlas`
| Vec | Načo |
|---|---|
| `script.redimo_domov_povedz` | povie text: `text`, `miestnost` (id, alebo `dom`), `naliehave` (áno len pri nebezpečenstve; pre `dom` je to poplach a bežné hlásenie preruší); s `naliehave` aj `vsade`: dym, plyn a voda zaznejú aj v izbe s vypnutými hláseniami; s `plati_kym` (prepínač) a `plati_od` (čas v sekundách) zaznie, len kým je prepínač od toho času bez prerušenia zapnutý, napríklad kým zvoní ten istý budík; po vypnutí stíchne aj uprostred vety |
| `script.redimo_domov_napis` | pošle text do telefónov z roly `oznamenia.telefony`; bez nich, alebo keď sa do pol minúty nedá poslať ani do jedného, ako upozornenie v aplikácii; `obrazok` (cesta `/media/local/…`) dostanú len telefóny osôb zo zoznamu `osoby` (id z profilu), so `sukromne` nedostane nikto iný ani text; s `potichu` telefón nezazvoní ani sa nerozsvieti; `{poslane}` počíta vybrané telefóny. Pri súkromnej správe s `potvrdit` vráti namiesto počtu zoznam `prijali` s osobami, ktorým služba potvrdila odoslanie aspoň na jeden telefón. Prečítanie správy sa nezisťuje |
| `input_boolean.redimo_domov_ticho` | tichý režim: nič nenaliehavé sa nepovie, len napíše |
| `input_datetime.redimo_domov_noc_od`, `…_noc_do` | noc: platí rovnaké ako pri tichom režime |
| `input_boolean.redimo_domov_dovolenka` | domácnosť je dlhšie preč |
| `sensor.redimo_domov_bdenie` | `hore`, kým je v dome niekto hore, inak `pokoj`; pozri Kým je niekto hore |
| `input_text.redimo_domov_vypnute_dnes` | čo človek vypol len na dnes; čítať len cez makro `vypnute_dnes()`, pozri Vypnuté na dnes a skúška nanečisto |
| `script.redimo_domov_predvolene` | vráti pomocníkom Redimo Domov hodnoty z `nastavenia` (`{entita: hodnota}`); volá ho tlačidlo na stránke Domov po otázke, dieťa a hosť z vlastného účtu nie |
| `redimo_domov.jinja` | makrá: `niekto_doma()`, `cas_slovom()`, `teplota_slovom()`, `zoznam_slovom()`, `pocet_slovom()`, `dlzka_slovom()`, `kde()`, a ešte `cislo_slovom()`, `je_noc()`, `je_ticho()`, `miesto()`, `svetla_domu()`, `poschodia_domu()`, `telefony_osob()`, `niekto_hore()`, `upokojil_sa()`, `dom_spi()`, `termin_od()` (najbližší termín opakovania), `sviatok()`, `volno_komu()`, `clen()` a `clen_uctu()` (člen podľa mena alebo účtu), `vypnute_dnes()` a `vypnute_na_dnes()` |

- Povel z aplikácie (makro `z_aplikacie(context)`, alebo `bez_hlasenia`, ktoré skript dostal a odovzdá aj skriptu, čo volá)
  `povedz` nepovie ani nenapíše, odpoveď je len v aplikácii, naliehavé zaznie aj tak a prehľad spustený z aplikácie sa neráta za vypočutý.
- `povedz` vráti `povedane` a `napisane`. Skript je zapnutý, kým hlásenie naozaj znie. Kto niečo púšťa, zastavuje alebo
  vypína, počká na jeho koniec, inak ho pretne. Hlásenie, ktoré by čakalo viac než minútu, sa len napíše. Poplach nečaká:
  bežné hlásenie preruší a do pár sekúnd zaznie, prerušené sa už nezopakuje, len napíše. Viac poplachov ide po poradí. Pri
  nebezpečenstve hovorí najprv miestny hlas, lebo nepotrebuje internet. Miestnosť, ktorá nemá čím hovoriť, správu napíše,
  pri nebezpečenstve sa ozve celý dom.
- Makro vracia text. `niekto_doma()`, `je_noc()` a `je_ticho()` vrátia `true` alebo prázdny text, preto sa dajú použiť
  v `if` aj v podmienke. Prázdny je dom, len keď to vieme o každom členovi. Neznámy údaj znamená, že niekto doma je, hosť sa ráta,
  len keď je doma určite.
- `cas_slovom(cas, tvar)` má tvary `je`, `o` a `na`, napríklad „je pol siedmej“, „o siedmej“, „na siedmu“. Presný opis
  každého makra je pri ňom v súbore.
- `sviatok(deň)` je názov dňa, v ktorý sa na Slovensku nepracuje, aj Veľkého piatka. Zoznam je na jedinom mieste, v
  `custom_components/redimo_domov/sviatky.py`. `volno_komu(názov udalosti)` povie, či celodenná udalosť znamená voľno a komu. Čo nie je isté, voľno nie je.

Na bežné otázky (teplota, okná, počasie, kalendár, meniny, kto je doma, čo vieš) odpovedá modul `otazky`, v novom dome zapnutý
vždy, aj bez účtu AI a bez internetu. Vetu, na ktorú odpovie iný zapnutý modul, `otazky` cez `modul("…")` vynechá, aby na ňu mal
nárok len jeden. Jediný smie mať vo vetách `responses`, teda vlastné znenie toho, keď dom vete nerozumie, lebo platí pre celý dom.
Meniny číta z `rano_vecer/meniny.tpl`, iný cudzí súbor si modul načítať nemôže.

Modul nikdy nehovorí ani neposiela správy inak.

## Kto je doma podľa domácej siete
Modul `pritomnost` pridá k telefónom v Home Assistante druhý zdroj: či je telefón člena v domácej sieti. Nie je to balík v Home
Assistante, ale program `jadro/kardea/bin/kardea_pritomnost.py` na stroji `mozog`. Spúšťa ho každú minútu časovač
`redimo-domov-pritomnost.timer`, ktorý nasadí krok `09-moduly`. Pri vypnutom module program len upratá, čo po ňom ostalo.
- **Výber robí člen sám** v nastaveniach integrácie, voľba Môj telefón v domácej sieti. Dom si zapamätá adresu zariadenia, z
  ktorého formulár otvoril, a len keď je to súkromná adresa IPv4. Zoznam zariadení siete nikde neukazuje, za iného člena to
  nevyberie nikto, ani správca. Zrušiť to môže kedykoľvek, adresa sa zabudne hneď. Voľba je v menu, len kým modul beží.
- **Ako sa pozerá:** telefónu pošle prázdny datagram UDP, jadro sa ho spýta na MAC (ARP) a z tabuľky ARP si program vezme len
  hľadané adresy a MAC. MAC sa naučí od adresy z formulára, potom hľadá podľa nej. Keď sa telefón na svojej adrese neozve, prezrie
  podsieť, najviac raz za päť minút a najviac /22. Bez práv správcu a bez internetu.
- **Výsledok** je `device_tracker.redimo_domov_pritomnost_…` s druhom `router`, ktorý program pridá k osobe člena v Home Assistante.
  Moduly sa preto nemenia, v profile má mať člen v poli `pritomnost` svoju osobu (`person.…`). Osoba je doma, keď ju vidí aspoň
  jeden zdroj: „doma“ zo siete má Home Assistant prednostne pred polohou z telefónu.
- **Preč** (`not_home`) je člen až po 15 minútach ticha v sieti, lebo spiaci iPhone sieť na chvíľu opúšťa. Vtedy o osobe rozhoduje
  poloha z telefónu ako doteraz.
- **Keď si program neverí**, hlási `unavailable` a osoba sa riadi len ostatnými zdrojmi: keď neodpovedá router, keď zmiznú všetky
  sledované telefóny naraz (do piatich minút, napríklad reštart routera alebo výpadok Wi-Fi) a keď je na adrese telefónu iné
  zariadenie, lebo si telefón zmenil súkromnú adresu. Nikoho to z domu nepošle.
- **Po reštarte Home Assistanta** má osoba posledný stav hneď, uložený v `.storage/redimo_domov_pritomnost`. Ukladá sa len
  posledný stav, na stroji `mozog` v `/var/lib/kardea/pritomnost.json`. Program nič nehlási nahlas ani do telefónu.
- **Router cez integráciu Home Assistanta:** ak ho domácnosť má, jeho `device_tracker` telefónu sa dá pridať k osobe priamo v
  časti Nastavenia, Ľudia. Home Assistant ho spojí s ostatnými zdrojmi rovnako, program ho na to nepotrebuje.
- Ako to dopadlo, vidí člen v tej istej voľbe: či ho dom v sieti vidí, kedy sa telefón ozval naposledy a prečo dom sieti práve
  neverí. `kardea_pritomnost.py stav` na stroji `mozog` vypíše len počty, bez mien a adries.

### Návod pre človeka
1. Správca zapne modul: `bin/domov suhlas pritomnost ano`. Do minúty sa v Home Assistante v
   časti Nastavenia, Zariadenia a služby, Redimo Domov, Nastaviť objaví voľba Môj telefón v domácej sieti.
2. Každý člen, ktorý chce, ju otvorí **na svojom telefóne pripojenom na domácu Wi-Fi** a vyberie Toto zariadenie je môj telefón.
   V aplikácii má byť Home Assistant otvorený cez domácu adresu, nie cez adresu z internetu.
3. Na iPhone a Androide nastavte pre domácu Wi-Fi pevnú súkromnú adresu, nie meniacu sa. Inak dom telefón po zmene stratí a
   treba ho vybrať znova.

**Čo dom vidí:** len či je vybrané zariadenie práve v domácej sieti a kedy sa ozvalo naposledy. **Čo nevidí:** polohu, čo na
telefóne robíte, ani iné zariadenia v sieti; tie neukladá ani nevypisuje. Nič z toho neodchádza z domu. **Ako to vypnúť:** člen v
tej istej voľbe vyberie Zrušiť, v domácej sieti ma nesledovať. Celý modul vypne správca: `bin/domov suhlas pritomnost nie`, do
minúty zmizne stav z Home Assistanta aj z osôb a súbor na stroji `mozog`.

## Učenie z viet

Modul `ucenie` je vypnutý, kým človek nedá súhlas cez `bin/domov suhlas ucenie ano`. Krok `09-moduly` zapne a kontroluje
službu `redimo-domov-ucenie.service`. Po odvolaní súhlasu služba prestane čítať rozhovory a zmaže čakajúce vety aj vzory.

- Dom si zapíše text, čas, izbu a počet opakovaní pri chybách `no_intent_match` a `no_valid_targets`. Zvuk neukladá.
  Vynechá podozrivé kódy, heslá, čísla, hosťovské izby aj rozhovory, keď je doma hosť z profilu alebo jeho stav nepozná.
  Uchová najviac 200 viet, každú najviac 30 dní od posledného výskytu.
- Pri aspoň piatich vetách a novej vete od poslednej ponuky sa ozve najviac raz za týždeň cez deň mimo tichého režimu.
  Do snímača v Home Assistante ide iba počet. V Nastaveniach stránky Domov si správca vyžiada najnovších 50 viet.
  Pri čítaní i rozhodnutí dom overí účet. Každý správca odosiela číslo vety a vybraný význam naraz.
- Ponuka obsahuje bezpečné povely hlasom ovládaných zariadení, prezývky izieb a zariadení a vybrané povely zapnutých
  modulov s pevnými hodnotami z ich vzoriek, napríklad pridanie mlieka na nákup či spustenie päťminútovej minútky.
  Vetu možno aj zahodiť. Výber povel nevykoná.
- Návrh doplnku `naucene` potrebuje miesto na návrhy z kroku `10-agenti`. Kontroluje sa ako ostatné doplnky.
  Citlivé zariadenia neovláda. Človek si pozrie návrh cez `bin/domov ukaz`, schváli ho cez `bin/domov schval`
  a môže ho vrátiť cez `bin/domov vrat`. Vždy uvedie číslo návrhu. Schválené vety zostávajú v doplnku aj po vypnutí učenia.
- Podklady `nerozumene.json` dostane agent domácnosti iba po ďalšom súhlase `ucenie_agent`. Vzor pre ostatné domy
  sa pripraví po schválení povelu a cez [sieť domácností](SIET.md) odíde až po osobitnom schválení znenia.

## Vypnuté na dnes a skúška nanečisto
Človek vypne rutinu len na dnes vetou modulu `hlas`: „dnes ráno mi nič nehovor“ (`rano`), „dnes večer mi nič nepripomínaj“
(`vecer`), „dnes nezhasínaj“ (`zhasinanie`), „dnes nekontroluj okná“ (`okna`). Zapíše sa to do `input_text.redimo_domov_vypnute_dnes`
ako `vec@koniec`, koniec je najbližšia štvrtá ráno; ráno a večer vypnuté po polnoci platia pre to, ktoré ešte len príde. Pamäť
prežije reštart a skončí sama, nikto ju nemaže. Nová vec patrí do zoznamu `na_dnes` v balíku modulu `hlas`, do jeho viet a sem.

- Rutina sa pýta len makrom: `{% from 'redimo_domov.jinja' import vypnute_dnes %}{{ vypnute_dnes('zhasinanie') != 'true' }}`.
  Vlastnú kópiu pravidiel nemá. Druhý parameter je chvíľa vo tvare `2026-01-15T06:00`, na ktorú sa pýta skúška nanečisto.
- Vypnúť sa dá len to, čo dom robí sám. Na povel človeka („odchádzame“, „dobré ráno“) odpovedá ako vždy.
- Voda, dym, plyn a mráz sa nevypínajú nikdy. Okno v mraze dohľad hlási aj po „dnes nekontroluj okná“.
- Dieťa a hosť z vlastného účtu nevypnú nič a predvolené nastavenia nevrátia; hlasová jednotka účet nemá.

Na „čo by sa stalo, keby som teraz odišiel?“, „čo spravíš zajtra ráno?“ a „čo spravíš v noci?“ zavolá `script.redimo_domov_nanecisto`
s `kedy` (`odchod`, `rano`, `noc`) skript `redimo_domov_<modul>_nanecisto` každého nasadeného modulu, ktorý ho má (zoznam je
v balíku modulu `hlas`). Ten vráti `{veta}`, prázdnu, keď sa ho to netýka, a nič nezmení ani nezapíše: žiadna služba okrem
čítania, žiadna udalosť. Podmienky má z toho istého miesta ako rutina, buď ako makro šablóny (`[% macro rano_smie() %]`), alebo
je to rovno skript rutiny s premennou, ktorá ho zastaví pred prvou zmenou (`odchadzame` s `nanecisto: true`).

## Prosba o pomoc
Keď dom potrebuje ruky, modul o to nepožiada celý dom, ale pošle udalosť `redimo_domov_prosba`. Modul `prosba` potom poprosí
jedného človeka, ktorý je doma, overí výsledok a dodrží, čo platí pre všetkých: jedna prosba naraz, tri prosby za deň, nie v noci,
počas filmu ani rozhovoru, hosťa nikdy a dieťa len s povolením. Nebezpečenstvo (voda, dym, plyn) sem nepatrí, to sa hlási hneď.

| Pole | Čo je |
|---|---|
| `vec` | označenie do 160 znakov, ktoré sa nemení, kým trvá tá istá vec, so začiatkom `<id modulu> `; tú istú vec dom prijme raz a do týždňa po jej konci znova nie |
| `co` | čo treba urobiť, neurčitkom, do 160 znakov: „vymeniť batériu v zariadení Okno“; dom povie „V kuchyni treba …“ |
| `miesto` | id miestnosti z profilu alebo oblasti Home Assistanta, alebo prázdny text |
| `preco` | jedna veta do 200 znakov: „Batéria je slabá.“ |
| `hotovo` | podľa čoho sa pozná, že je hotovo: `{"entita": …, "stav": [stavy]}`, `{"entita": …, "nad": číslo}`, alebo `{}`, keď sa to overiť nedá |
| `deti` | `true`, keď o to smie poprosiť aj dieťa, ktorému to rodič povolil |

- Modul pošle prosbu, len keď je `modul("prosba")`, a namiesto doterajšieho hlásenia, nie popri ňom, ani hovoreného, ani
  písaného. Za ohlásené si ju zapíše, až keď je jej `vec` v `rad` alebo `bolo` odpovede internej služby `redimo_domov.prosby`.
  Pri plnom rade ju prosba neprijme a modul ju o chvíľu pošle znova.
- Čo nikto neurobil, vráti prosba do správy o údržbe modulu `dohlad`. Batériu a zariadenie, ktoré sa neozýva (`dohlad bateria `,
  `dohlad ticho `, `dohlad tyzden `, `dohlad nikdy `), tam dohľad nájde sám, ostatné zapíše prosba.
- Prosbu, ktorá išla len do telefónu, uzavrie len ten, koho dom prosil: tlačidlom alebo zo svojho účtu v aplikácii. Kto, o čo
  a ako to dopadlo, povie dom len prosenému, keď ho pozná podľa účtu. Hlasová jednotka účet nemá.

## Kým je niekto hore
Dom nikdy nič nezhasne, nevypne, nestíši ani neuberie z tepla len preto, že je toľko a toľko hodín. **Každý čas, po ktorom modul
niečo uberá, znamená „najskôr od“.** Modul sa k tomu času ešte spýta, či je niekto hore, a keď je, počká a dokončí to sám, len čo
sa dom upokojí. Platí to pre každý modul aj doplnok, natrvalo.

O tom, či je niekto hore, rozhoduje jediné miesto, `sensor.redimo_domov_bdenie`; nasadí sa s modulom `hlas`. Znamením človeka je
pohyb, vypínač, televízor či hudba, ktoré niekto pustil, slovo do hlasovej jednotky, otvorené dvere, príchod domov, tlačidlo a
telefón v ruke. Po poslednom znamení sa ešte čaká: tri štvrte hodiny v dome so snímačmi pohybu, dve hodiny bez nich alebo kým
niektorý neodpovedá, a štyri hodiny, kým ide televízor. Pred snímačmi chodí aj mačka, preto tri hodiny po začiatku noci samotný
pohyb nestačí. „Dobrú noc“ stav skončí hneď a tri minúty potom sa cesta do postele neráta, „som hore“ alebo „nechaj svietiť“ ho
podrží tri hodiny.

| Makro | Kedy je `true` | Načo |
|---|---|---|
| `niekto_hore()` | práve teraz je niekto hore | než niečo zhasneš alebo vypneš |
| `upokojil_sa(od)` | od času `od` (sekundy) bol dom aspoň chvíľu v pokoji | čo má po upokojení platiť až do rána, napríklad nočná teplota; cesta po vodu o druhej ju nezruší |
| `dom_spi()` | tichý režim, alebo je noc a dom sa po jej začiatku už upokojil | nočná hlasitosť |

```yaml
triggers:
  - trigger: time                                  # najskôr od
    at: input_datetime.redimo_domov_svetla_noc_cas
  - trigger: state                                 # a potom hneď, ako sa dom upokojí
    entity_id: sensor.redimo_domov_bdenie
    to: "pokoj"
  - trigger: time_pattern                          # reštart uprostred noci a čo sa zabudlo až nad ránom
    minutes: "/10"
conditions:
  - "{% from 'redimo_domov.jinja' import niekto_hore %}{{ not niekto_hore() }}"
```
- **Koniec, ktorý si človek vypýtal, platí presne.** „Vypni o desiatej“, odložené vypnutie ani dĺžka polievania na nič nečakajú.
- **Prázdny dom nie je noc.** Keď vieme, že doma nikto nie je, zhasína a uberá sa hneď.
- **Bezpečnosť hodiny ani tento stav nemenia:** mráz, strop teploty, voda, dym a plyn.
- **Čo sa pridáva, nečaká.** Rozsvietiť, začať kúriť alebo zazvoniť smie modul presne na čas.
- Nočné ticho pre hlásenia (`je_ticho()`) sa riadi hodinami ďalej, vo vedľajšej izbe môže niekto spať.
- **Dom bez snímača pohybu** nevie, či v izbe niekto potichu nečíta. Modul sa preto najprv raz spýta, počká štvrť hodiny a zhasne,
  len keď sa nikto neozve. Čo človek potom rozsvieti znova, tú noc už nechá.
- **Snímač, ktorý neodpovedá** (`unavailable`, `unknown`), neznamená, že všetci spia. Kým môže byť niekto doma, ostane cez deň
  stav `hore`. V noci sa dom raz spýta sám a `pokoj` je, až keď sa štvrť hodiny nikto neozve. Modul sa potom už nepýta, spozná to
  podľa atribútov: `opytane` je novšie než `naposledy`. Kým sa nedá zistiť ani stav `sensor.redimo_domov_bdenie`, platí, že je
  niekto hore. V dome, ktorý túto entitu vôbec nemá, to neplatí.
- V teste patria ku každému takému miestu štyri deje: niekto je hore aj po nočnej hodine, všetci spia a niečo ostalo zapnuté,
  návrat o tretej ráno a reštart uprostred.

## Nové zariadenie
Zariadenie, ktoré dnes pribudlo v Home Assistante, má fungovať dnes, nie po ďalšom vydaní. Integrácia `redimo_domov` ho zbadá
sama, do piatich minút sa raz opýta, v ktorej je miestnosti, a po odpovedi ho dom zaradí tam, kam patrí. Modul preto:
- **Nikdy nemá zoznam zariadení ani druhov napevno.** Zariadenia izby hľadá podľa jej oblasti (`svetla_domu()`,
  `area_entities()`), alebo ich má v roli.
- **Pri roli, do ktorej nové zariadenie patrí bez rozmýšľania, uvedie v `modul.json` pole `nove`:** doménu a typy, napríklad
  `"nove": {"binary_sensor": ["motion", "occupancy"]}`. Prázdny zoznam znamená každý typ. Do roly s `{miestnost}` sa zariadenie
  zapíše k izbe, ktorú povedal človek, a modul sa hneď nasadí znova. Čo v roli už je, sa nemení. Do `svetla.pohyb_{miestnost}` ide
  snímač, len keď človek povie, že má rozsvecovať. Vypínač, na ktorom je svetlo, má typ `svetlo`.
- **Kde má rozhodnúť človek, pole `nove` nedáva.** Citlivé zariadenie (zámok, brána, alarm, uzáver, ohrev, kamera) sa samo
  nezaradí nikdy, zapne ho len správca v profile.

## Ako sa má modul správať
1. **Človek má prednosť.** Čo zmenil rukou, modul nevráti späť, kým nepríde ďalšia prirodzená chvíľa (iný čas, prázdna
   izba, ďalší deň).
2. **Prežije reštart.** Po štarte si z času a stavov zistí, čo má platiť, a dobehne, čo zmeškal, ak to má ešte zmysel.
3. **Výpadok jedného zariadenia nezastaví zvyšok.** Volania majú `continue_on_error`, dôležitá vec má náhradu.
4. **Bez internetu robí všetko podstatné.** Počasie, rádio a AI sú navyše.
5. **Nič citlivé.** Zámky, brány, dvere, garáž, alarm, kamery ani uzávery modul neotvára, neodomyká ani nevypína. Zatvoriť
   vodu pri úniku smie, len keď to správca povolil v profile.
   Jediná výnimka: modul závlaha smie otvoriť okruhy zo svojej roly `zavlaha.okruhy`, najviac na hodinu. Hlavný ventil nikdy.
6. **Neotravuje.** Tú istú vec pripomenie raz, najviac raz za deň znova. V noci hovorí len pri nebezpečenstve.
7. **Nevymýšľa si.** Keď údaj nie je alebo je starý, povie to alebo ho vynechá. Čo neoverila, netvrdí.
8. **Nezaťažuje.** Reaguje na zmenu stavu alebo najviac raz za minútu. Žiadne nekonečné čakanie, každé čakanie má strop.
9. **Čas znamená najskôr od.** Kým je niekto hore, hodiny samy nič nezhasnú, nevypnú, nestíšia ani neuberú z tepla.
10. **Nové zariadenie berie hneď**, bez nového vydania a bez úpravy modulu.
11. **Vie povedať prečo.** Čo automatizácia zmení, to si integrácia zapíše sama a „čo si dnes robila?“ to povie aj s dôvodom.
    Dôvod je v module `samokontrola`, slovník `DOVODY`; bez neho zaznie meno automatizácie, preto má byť zrozumiteľné.

## Vety
- Píšu sa s diakritikou, varianty bez nej doplní nástroj sám. Zámery sa volajú `RedimoDomov<Modul><Čo>`.
- Odpoveď je v balíku v `intent_script` s rovnakým menom zámeru. Modul používa len vlastné pravidlá a zoznamy
  `redimo_domov_<id>_…` a z Home Assistanta `area`, `floor` a `name`.
- Slová „prosím“ a „môžeš“ Home Assistant z vety vynechá, vo vzore preto nesmú byť.
- Po každej odpovedi hlasová jednotka prestane počúvať. Ak sa dom potrebuje opýtať, povie aj to, že človek musí pred odpoveďou
  znova vysloviť budiace slovo. Počúvanie bez oslovenia sa vráti v niektorej z ďalších verzií, keď bude bezpečne rozlišovať ticho.
- Odpoveď je krátka, v ženskom rode, bez skratiek, čísla a časy slovom tak, ako sa povedia nahlas.
- `vzorky.json` má aspoň desať viet, ako ich ľudia naozaj povedia, a tri podobné, ktorým modul rozumieť nemá:
```json
[{"veta": "zobuď ma o pol siedmej", "zamer": "RedimoDomovBudikNastav", "hodnoty": {"cas": "06:30"}},
 {"veta": "koľko je hodín", "zamer": null}]
```

## Čo ukázal skutočný Home Assistant
Toto virtuálny čas ani pomocník v testoch neodhalia, každý bod raz pokazil hotový modul:
- **Prehrávač v stave `off` nehlási hlasitosť ani stíšenie.** Kto ich chce vrátiť, musí si ich pamätať z času, keď hral.
- **Zvuk sa posiela len ako `media-source://…`.** Adresu `/local/…` integrácia prehrávača často nepreloží.
- **`play_media` nezaručí, že reproduktor hrá.** Počkaj na `playing` so stropom a maj náhradu. Aj `playing` môže byť ticho.
- **Pomocník `input_text` má strop 255 znakov.** Zoznam, ktorý rastie s domácnosťou, patrí do atribútov spúšťaného
  template senzora, ten prežije aj reštart. Kým nemá prvý zápis, je `unknown`, po premenovaní chýba.
- **Pri štarte sú všetky `last_changed` čerstvé.** Podmienku „nezmenilo sa pred chvíľou“ štart preto nesmie použiť.
- **Najprv urob, potom si zapíš, že je hotovo.** Opačne sa po výpadku správa ani povel už nezopakuje.
- **Izba môže mať viac prístrojov toho istého druhu**, napríklad klimatizáciu aj hlavicu. Priemer aj povel sa rátajú zo všetkých.
- **Po polnoci je „zajtra“ ešte dnešné ráno.** V odpovedi hovor deň podľa kalendára, inak si veta odporuje.
- **Služba môže potichu nič neurobiť.** Kamera, ktorá obraz nedá, nechá v súbore starú snímku a chybu nepovie. Entita
  `notify` pošle len text, obrázok prijme iba služba `notify.mobile_app_…` toho istého telefónu.
- **Udalosť, ktorú modul sám vyvolá, ho nesmie spustiť znova**, a dva behy v tej istej minúte nesmú poslať to isté dvakrát.
- **Nesplnená podmienka ukončí len svoj blok.** Vo vetve `then`, `choose` a `repeat` sa pokračuje krokom za ňou. Celý skript
  ukončí až `stop`.
- **`continue_on_error` nezachytí každú chybu.** Zlá šablóna, chýbajúca služba a nečakaná chyba integrácie skript ukončia, aj keď
  nastali v skripte, na ktorý sa čaká. Povel, od ktorého závisí bezpečnosť, a hlásenie preto spúšťaj cez `script.turn_on`.
  Keď na výsledku záleží, počkaj so stropom, kým `script.…` nie je `off`, a over, čo sa naozaj stalo. Makro na to má každý modul
  vlastné, lebo sa musí dať skopírovať ako jeden priečinok. Pri `parallel` dobehnú všetky vetvy, chyba príde až po nich.
- **`script.turn_on` nepovie, že sa skript nezačal.** Premenovaný skript alebo priveľa behov prejde potichu. Za ohlásené preto
  platí len to, čo sa naozaj začalo: atribút `last_triggered` je novší než čas tesne pred povelom.
- **Porucha a to, či o nej človek vie, sú dve veci.** Porucha platí hneď, „ohlásené“ až po hlásení. Jeden prepínač na oboje by
  poruchu buď zatajil, alebo by pokazené zariadenie znova pustil.
- **Povel na pozadí môže zariadenie vykonať až po zmene, ktorá ho zrušila.** Hlas aj hudba sa pripravujú niekoľko sekúnd. Dôvod
  povelu over tesne pred ním aj hneď po ňom a to, čo medzitým prestalo platiť, vráť späť.
- **Povel, na ktorý zariadenie nikdy neodpovie, ostane visieť a zaberá miesto do `max`.** Poistka, ktorá beží stále, ho musí
  pri ďalšej kontrole zrušiť (`script.turn_off`), inak jedno mlčiace zariadenie zoberie ochranu všetkým.
- **Každý zámer z `intent_script` dostane AI ako nástroj.** Čo musí potvrdiť človek, v ňom byť nesmie, odpovedá integrácia.

## Skúška
`python3 -m pytest -q testy/test_moduly.py` skúša každý priečinok v `jadro/moduly/` sám, netreba ho upravovať. Vety skúša,
len keď sú dostupné balíky `hassil` a `home_assistant_intents`, inak ich preskočí. Správanie modulu si autor vyskúša vo vlastnom teste s
pomocníkom `testy/pomoc_moduly.py`: `vyhodnot()` vyhodnotí šablónu, `Dom` púšťa automatizácie a skripty vo virtuálnom
čase. `kazdy_povel(dej, slub)` prehrá dej znova pre každý povel, ktorý modul poslal, a nechá ho skončiť nečakanou chybou. Dôležitý
sľub modulu musí platiť aj vtedy. Skutočný Home Assistant to nenahradí.

Nový modul zmení aj doklad pre človeka a zoznam modulov. Po jeho pridaní preto pustite aj `testy/test_krok_moduly.py` a
`testy/test_krok_odovzdanie.py`. Prvý odsek časti „Čo povedať“ v `NAVOD.md` sa vypíše do dokladu, dajte doň len vety,
ktoré fungujú vždy.

## Doplnky
Čo si domácnosť napíše sama, leží na stroji `mozog` v `/opt/kardea/doplnky/<meno>/`. Priečinok `doplnky` je jej vlastný
Git, aktualizácia jadra sa ho nedotkne. `<meno>` má 2 až 24 znakov `a-z`, `0-9` a `_`. Každý doplnok má `NAVOD.md`, testy
v `testy/test_….py` a `doplnok.json`:

```json
{"nazov": "Akvárium", "popis": "Svetlo a krmenie rýb.", "verzia": "1.0.0", "modul": "doplnok_akvarium",
 "pre_verziu": "2027.1.0", "licencia": "AGPL-3.0"}
```
- `modul` je `doplnok_<meno>`, keď je doplnok sám modulom, inak modul jadra, ku ktorému patrí. `pre_verziu` je vydanie, s
  ktorým bol vyskúšaný.
- Doplnok, ktorý je modulom, má tú istú stavbu ako `jadro/moduly/<id>/`. V `modul.json` má `id` `doplnok_<meno>`, všetko v
  Home Assistante sa preto volá `redimo_domov_doplnok_<meno>…`. Zapne ho `bin/domov modul zapni doplnok_<meno>`.
- Keď má rovnaké meno modul jadra, platí ten. Doplnok sa z Home Assistanta odstráni a kontrola to povie. Zvuk s menom, ktoré
  už niekto má, doplnok vyradí.
- Doplnok s chybou ostane, ako bol, a ostatné moduly sa nasadia aj tak.

**Doplnok od agenta domácnosti** príde ako návrh (krok `10-agenti`) a nasadí sa, až keď ho človek schváli. Schválený nesie súbor
`.od-agenta`. Kým ho má, platia preň pri každom nasadení prísnejšie pravidlá (`jadro/kardea/bin/kardea_doplnok.py`):
- V balíku smú byť len pomocníci, skripty, automatizácie, `template` a odpovede na vety. Vlastný program na zvuk nie, bežal by
  s právami správcu.
- Vlastný snímač smie mať druh (`device_class`) len `date`, `duration`, `energy`, `monetary`, `power` alebo `timestamp`. Podľa ostatných si
  moduly domu vyberajú, čomu veria: vymyslený snímač vody by spustil poplach a zatvoril ventil.
- Každé zariadenie musí byť v povele vymenované a každý povel ide cez službu `redimo_domov.vetva`. Strážca pri ňom vždy znova
  posúdi skutočné zariadenie. Doplnok preto smie len na to, čo smie ovládať aj hlas, a zámok, brána, alarm, kamera, uzáver ani ohrev
  to nikdy nie je, ani v skupine. Rovnako sa posudzujú zariadenia, ktoré návrh dáva do rolí v profile.
- Šablóny vypĺňa oddelený proces bez práv z profilu bez ľudí (`osoba_1`, `osoba_2`). Meno človeka v doplnku byť nesmie.

Kto si doplnok prevezme do vlastných rúk, súbor `.od-agenta` na stroji `mozog` zmaže.

`bin/domov balik <meno>` z doplnku vyrobí archív, ktorý sa dá ponúknuť Redimu, pozri [KANAL.md](KANAL.md).

## Úprava modulu jadra
Čo chce domácnosť zmeniť v module jadra, zmení v jeho kópii. `kardea_moduly.py doplnok <id>` ju pripraví v
`/opt/kardea/doplnky/<id>/`. Úpravu spozná program podľa poľa `zaklad` v `doplnok.json`, je to odtlačok modulu, z ktorého vznikla.
Priečinok aj `id` sa volajú ako modul jadra. Vlastný modul nesmie mať ani jedno, preto sa tieto dve veci zameniť nedajú. Úprava sa
nezapína, platí so svojím modulom. Mohla prísť z iného domu skupiny ([SIET.md](SIET.md), Spoločný vývoj), preto jej šablóny aj
program na zvuk bežia v oddelenom procese bez práv, siete a trezora. Odkazy v YAML (`&` a `*`) mať nesmie. Token pamäte nevidí,
doplní sa jej až potom a len tam, kam ho posiela hlavná verzia.

Úprava z iného domu, ktorú nepotvrdil správca, má vedľa svojho priečinka značku `.<id>.z-domu`. Smie zmeniť len to, čo dom povie, časy
a jas svetla, inak platí hlavná verzia. Keď domácnosť niektorý jej súbor zmení sama, značka prestane platiť a úprava je jej vlastná.

**Ktorý modul platí.** Vrstvy sú tri a platí najvyššia: hlavná verzia, nad ňou úprava domácnosti a nad ňou modul zo zapnutej
vetvy skupiny. Úprava počká, kým jej modul mení vetva, a prestane platiť, keď hlavná verzia zmení modul, z ktorého vznikla.
Chybná úprava ani chybný modul z vetvy nič nezastavia: platí namiesto nich vrstva pod nimi, ostatné moduly sa nasadia a kontrola
povie dôvod. Vlastné moduly `doplnok_<meno>` žiadny modul jadra nenahrádzajú, do tohto poradia preto nepatria.

## Nasadenie
`kardea_moduly.py over|nastav` na stroji `mozog`: overí profil a moduly, vyplní šablóny, zapíše súbory do Home Assistanta,
nechá ich skontrolovať a až potom ich načíta. Keď kontrola neprejde, vráti doterajší stav. Vypnutému modulu odstráni jeho
súbory. Robí to krok `09-moduly`. `kardea_moduly.py zoznam` vypíše moduly a čo sa pýtajú.

Zvuky zapisuje do `/media/redimo_domov/`, reštart kvôli nim netreba. Po zápise aj pri kontrole sa Home Assistanta spýta,
či zvuk nájde. Adresu `/local` nepoužívaj, niektoré prehrávače ju neprijmú. Súbor v `/media`, ktorý program sám
nezapísal, neprepíše ani nezmaže. Keď taký súbor má cestu nášho zvuku, nezapíše nič a povie to.

`bin/domov modul zapni|vypni <id>` zmení modul v profile, najprv ho skontroluje a doterajší odloží. V Home Assistante sa
to prejaví krokom `09-moduly`. Poistka teploty je súčasť jadra a nasadí sa vždy.
