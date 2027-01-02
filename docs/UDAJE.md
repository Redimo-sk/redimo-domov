# Údaje domácnosti
Údaje patria domácnosti. Tu je, kde všade sú, čie sú, ako dlho sa držia a ako ich dostanete von bez Redima a bez agenta.

## Ako si ich vybrať
V Proxmoxe vyberte svoj počítač, potom Shell, a napíšte `cd /opt/redimo-domov`.

| Príkaz | Čo urobí |
|---|---|
| `bin/domov udaje vyber` | jeden zašifrovaný súbor so všetkým, čo dom o domácnosti vie, okrem osobných vecí jednotlivých členov |
| `bin/domov udaje vyber --osoba jana` | len to, čo sa týka jedného človeka; `jana` je jeho id z profilu domácnosti |
| `bin/domov udaje vyber --nezasifrovany` | to isté ako obyčajný ZIP. Kto ho dostane do ruky, prečíta si ho |

1. Program najprv povie, čo v súbore bude, a spýta sa. Potom vymyslí heslo a ukáže ho raz, len na obrazovke. Odpíšte si ho.
2. Výpis ostane v `/var/lib/redimo-domov/udaje/`, prečíta ho len správca počítača. Do svojho počítača ho skopírujete príkazom,
   ktorý program na konci vypíše.
3. Súbor je stránka. Otvorte ju na počítači v prehliadači, zadajte heslo a uložte archív ZIP. Internet na to netreba a stránka
   sa s nikým spojiť nevie. V telefóne sa otvoriť nemusí.
4. V archíve otvorte `PRECITAJTE.html`. Je v ňom, čo je v ktorom súbore, koľko záznamov má výpis a koľko ich je v dome, čo sa
   nepodarilo prečítať a kde nájdete to, čo vo výpise nie je.
5. Po siedmich dňoch súbor zmaže nočná kontrola. Kópie, ktoré si spravíte, nezmaže nikto.

**Smie to len človek** vo svojom termináli ako správca počítača. Agent, hlas ani časovač nie: výpis by odišiel tomu, komu nepatrí,
napríklad do účtu AI. Program nič neposiela a v databáze, v Home Assistante ani v nastavení nič nezmení.

**Odpočty po zrušení členstva.** Zrušením členstva sa končí prístup. Číslo autora zostane pri odpočte aj po zrušení členstva
a výmene merača. Zmazanie výpisu ani odchod domu zo siete nevymaže miestnu evidenciu. Po úplnom odstránení databázy
domu v nej nezostanú ani odpočty, ani čísla autorov. Staršie zálohy a uložené výpisy treba riešiť osobitne.
Program odpočtov zatiaľ nevie samostatne vymazať prepojenie autora s jeho zápismi.

**Osobné veci členov** vidí v dome len ten, komu patria, správca nie ([CLENOVIA.md](CLENOVIA.md)). Spoločný výpis ich preto len
spočíta a každý ich dostane vo svojom. Čo hovorí aj o niekom inom, vo výpise jedného človeka nie je, tiež sa len spočíta. Meno sa
spozná aj v iných pádoch, radšej sa vynechá veta navyše.

**Heslá a kľúče** vo výpise nie sú, len ich mená. Hodnoty z trezora program vo výpise hľadá a nahradí značkou, rovnako všetko,
čo ako heslo alebo kľúč vyzerá.

## Kde údaje sú
Tabuľky databázy `kardea` sú na stroji `mozog`. „Pripravené“ znamená, že tabuľka je, ale dnešná verzia do nej nič nepíše.

| Čo to je | Kde je | Čie je | Ako dlho sa drží | Vo výpise |
|---|---|---|---|---|
| Ľudia, miestnosti, roly zariadení, moduly, súhlasy a nastavenie domácnosti | `/etc/kardea/domacnost/` | domácnosti | kým to nezmeníte | áno |
| Staršie, rozrobené a skúšané nastavenie domácnosti | `/etc/kardea/domacnost-zalohy/`, `/etc/kardea/domacnost-navrh/`, `/etc/kardea/domacnost-skuska/` | domácnosti | staršie sa samo nemaže, ostatné sa prepisuje | len počet starších |
| Zapamätané vety; pri osobnej vete aj číslo člena z podpísaného členstva a údaj o výpočte významu | `znalosti` (spoločné), `znalosti_clenov` (osobné) | domácnosti, veta z telefónu člena | kým vetu nezmažete, najviac 5 000 viet; člen ich vidí a maže v nastaveniach Redimo Domov, Čo o mne dom vie | áno |
| Podklady na hľadanie v pamäti podľa významu: rad čísel a číslo vety, bez textu | Qdrant na stroji `mozog`, `/var/lib/qdrant/`, zbierky `znalosti_…` | domácnosti | kým vetu nezmažete | nie, sú to len čísla |
| Čo dom vie o človeku, pripravené | `poznatky` | človeka, o ktorom sú | kým platí | len v jeho výpise |
| Podklady na hľadanie, mapy pamäte a popisy fotografií, pripravené | `pamat_vektory`, `pamat_vektory_mistral`, `pamatove_mapy`, `vizualne_spomienky`; `/var/lib/qdrant/` | domácnosti | samo sa nemaže | áno, bez číselných podkladov |
| Odkaz, príjemca a pokusy o upozornenie | súkromné úložisko Home Assistanta | príjemcu | do prevzatia, najviac 30 dní, potom ostane len upozornenie na vypršanie | iba príjemcovi |
| Upozorňovanie pri príchode a posledná všeobecná téma v telefóne | súkromné úložisko Home Assistanta | člena | do zmeny voľby alebo témy | nie |
| Časy ukončenia práce spotrebičov a začiatku kúrenia alebo vysávania | súkromné úložisko Home Assistanta | domácnosti | najviac 512 časov na činnosť, záznamy staršie ako 8 dní sa vynechajú a zmažú pri ďalšom zápise tej istej činnosti | nie |
| Denné počty oslovení, nepochopení, opakovaní a návratov, ukážky len z bezpečných slov | súkromné úložisko Home Assistanta | domácnosti | posledných 7 dní používania, bez osôb, viet a zvuku | nie |
| Značka želania a číslo člena na doručenie výsledku | súkromné úložisko Home Assistanta | pôvodcu | do oznámenia výsledku, posledných 256 značiek | nie |
| Pripomienky, nákup a želania pre agenta | zoznamy úloh v Home Assistante | domácnosti | splnené pripomienky a kúpené veci zmiznú v noci | áno |
| Limity pripojených služieb AI: služba, percentá okien, čas obnovy, čas a zdroj merania; bez kľúča, účtu a rozhovoru | `/var/lib/kardea-brana/limity.json` na stroji `mozog` | domácnosti | prepisuje sa pri ďalšom meraní | nie |
| O čo dom koho poprosil a ako to dopadlo | súkromné úložisko Home Assistanta, adresátovi aj do jeho telefónu | domácnosti | čo dom komu povedal, dva dni, vybavené veci týždeň | nie |
| Meno člena, jeho účet a telefóny | `clenovia_ucty` | člena | ostane aj po zrušení členstva, inak by nikto nevedel, komu patria staré listiny | áno |
| Členstvá a práva | `skupina_listiny` | domácnosti | natrvalo | áno, vlastné a bez podpisov |
| Súhlas, že človeka pozná aj iný dom | `skupina_suhlasy` | človeka | natrvalo | len v jeho výpise |
| Čo dom dáva vedieť skupine, správy ľuďom a povely do iného domu | `skupina_vlastne`, `skupina_oznamy`, `skupina_povely`, `skupina_nastavenie` | domácnosti, osobné veci človeka | poplachy 90 dní, pohyb pri kamerách 30, poruchy a spoločné opravy 400, správy a povely 30 dní po konci platnosti, ostatné kým platí | áno, bez kľúčov; osobné len ich majiteľovi |
| Zmeny, ktoré čakajú na potvrdenie v telefóne | `skupina_ziadosti` | domácnosti | 30 dní po konci platnosti | nie |
| Podpis z telefónu k povelu do iného domu | `skupina_podpisy` | človeka | najviac deň po tom, čo ho druhý dom dostane | nie |
| Údaje iných domov skupiny a ich zašifrované zálohy | `skupina_domy`, `skupina_cudzie`, `skupina_dorucene`, `skupina_zalohy`, `skupina_kusky` | iných domov | najviac 30 dní po tom, čo dom odíde; spoločné riešenia ostávajú | len počet domov |
| Vlastné príspevky do siete domácností | `siet_zapisy`, `siet_tela` | domácnosti | správa, nasadenie, trápenie a práca na cieli 12 mesiacov, hodnotenie, posudok a hlas 36, ostatné bez lehoty; po 24 mesiacoch nečinnosti všetko | áno, len vlastné |
| Texty do siete, ktoré čakajú na vaše schválenie alebo na odoslanie | `siet_navrhy`, `siet_navrhy_obsah` | domácnosti | znenie zmizne, keď ho aj s prípadným balíkom prevezme iný dom alebo ho zahodíte, číslo a druh ostanú | áno |
| Ako vám poslúžili riešenia a rady od iných domov siete | `siet_skusenosti` | domácnosti | samo sa nemaže, po odchode iného domu zo siete zmizne; `bin/domov siet skusenost <id> zabudni` ho zmaže hneď | áno |
| Čo počítač v mene domácnosti podpísal do siete | `/var/lib/redimo-siet-pero/` na stroji `mozog` | domácnosti | natrvalo, aby pod jedno číslo nepodpísal dve znenia | nie, sú to odtlačky príspevkov |
| Spoločný záznam siete | `siet_uzavierky`, `siet_poverenia`, `siet_preukazy`, `siet_zrusenia`, `siet_odkazy`, `siet_baliky`, `siet_listy`, `siet_znacky`, `siet_tepy`, `siet_potvrdenky`, `siet_suhrny`, `siet_zoznamy`, `siet_vahy`, `siet_katalogy`, `siet_katalog` | siete | podľa [SIET.md](SIET.md) | len počet uzlov |
| Schránka rady siete, len v dome, ktorému centrála uznala spôsobilosť do rady | `siet_rada` | siete a domácnosti | podpisy k uzávierke, kým nevyjde, tepy 8 dní, ktorý uzol má ktorý kľúč 30 dní, po dlhom státí siete ešte 10 dní po konci kľúča v rade | nie |
| Čo dom podpísal ako člen rady | vlastná databáza podpisovača `/var/lib/redimo-siet-podpis` na stroji `mozog` | domácnosti | natrvalo, aby pod jedno číslo nepodpísal dve znenia; po obnove zo zálohy mu podpisovač neverí | nie, sú to odtlačky uzávierok |
| Správy s podporou a ponúknuté moduly | `kanal_vlakna`, `kanal_odchadzajuce`, `kanal_prijate`, `kanal_upozornenia`, `kanal_baliky` | domácnosti | samy sa nemažú, len upozornenie zmizne po vyriešení | áno |
| Počítadlá a kľúče spojenia s podporou | `kanal_prud`, `kanal_pokusy`, `kanal_zneplatnene_kluce` | domácnosti | pokusy deň, ostatné natrvalo | nie |
| Hlásenia domu, udalosti a poruchy (tie sú pripravené, nič ich ešte nezapisuje) | `hlasenia`, `udalosti`, `incidents` | domácnosti | samy sa nemažú | áno |
| Rozhovory a čo počuli hlasové jednotky, pripravené | `konverzacie`, `historia_interakcii`, `historia_suhrny`, `hlasove_udalosti` | domácnosti | samy sa nemažú | áno |
| Ľudia, zariadenia, rutiny a nastavenia v databáze, pripravené | `osoby`, `miestnosti`, `zariadenia`, `rutiny`, `budiky`, `ulohy`, `portal_podorys`, `domov_verzie`, `owner_shared_profiles`, `kardea_direktiva`, `ocakavane_nedostupne`, `hlasove_body` | domácnosti | samy sa nemažú | áno, bez prihlásenia k jednotkám |
| Odhad nákladov na AI: deň, druh práce (rozhovor, prepis reči), počet a suma v dolároch; bez textu rozhovorov a bez toho, kto sa pýtal | `naklady_ai`, posledné dva mesiace aj `/var/lib/kardea-brana/naklady.json` | domácnosti | samy sa nemažú | áno |
| Čo dom skutočne zmenil, čas, miestnosť, počet, automatizácia a dôvod | `dom_dennik` | domácnosti | 30 dní po súhlase, po odvolaní sa vymaže | áno |
| Kto prijal profil, zmenil modul alebo súhlas, pridal či odhlásil zariadenie | `portal_zmeny`, členstvá v `skupina_listiny` | správcu domácnosti | bez automatického mazania | áno |
| Súhlas člena s konkrétnym osobným kalendárom | `aplikacia_kalendar` | člena | do odvolania | len vo vlastnom výpise |
| Denníky domu, pripravené | `stav_historia`, `dostupnost_denna`, `dozor_epizody`, `udrzba_log`, `autonomia_dennik`, `autonomia_suhrn`, `bezpecny_web_log`, `dlp_audit_log`, `llm_model_log`, `spotreba_sluzieb`, `poznatky_pouzitie`, `ziva_skuska_log`, `iso_kpi_snapshots`, `iso_nezhody`, `ucenie_denna_uspesnost`, `ucenie_hodnotenie`, `ucenie_hodnotenie_llm`, `ucenie_naprava`, `kardea_zamery`, `kardea_novinky` | domácnosti | samy sa nemažú | áno |
| Merače a číselníky | `aplikacia_merace`, `aplikacia_ciselniky` | domácnosti | aj po výmene, bez automatického mazania | v spoločnom výpise aktuálneho domu |
| Odpočty a história opráv | `aplikacia_odpocty` | stavy sú spoločné, číslo autora je osobné | aj po oprave, bez automatického mazania | domácnosť dostane stavy bez autora, človek svoje zápisy s číslom autora v poli `osoba` |
| Telefóny a tablety v aplikácii, aj verejný kľúč zámku aplikácie, ak si ho človek zapol; pri telefóne dospelého odtlačok PIN-u na tablet so soľou (PIN sám nie), pri tablete počet a časy posledných 20 pokusov o PIN, dokedy je zadávanie zamknuté, za koho sa skúšalo a komu o tom ešte treba napísať | `aplikacia_zariadenia` | člena, spoločný tablet domácnosti | natrvalo aj po odhlásení, aby sa ich kľúč nedal použiť znova; kľúč zámku do jeho vypnutia; PIN do jeho zrušenia, nastavenia v inom telefóne alebo odhlásenia telefónu; pokusy do správneho PIN-u alebo konca zámku zadávania, správa do doručenia | áno, bez kľúčov, PIN-u a toho, za koho sa skúšalo |
| Kto budík naposledy nastavil v aplikácii: označenie budíka, člen, čas, opakovanie a kedy | `/var/lib/redimo-app/budiky.json` na stroji `mozog` | člena | kým sa budík nezmaže, nezmení ho niekto mimo aplikácie alebo ho niekto nenastaví znova | nie |
| Pozvánky do aplikácie, len ich odtlačky, pre koho sú a kto ich v aplikácii vydal | `aplikacia_pozvanky` | domácnosti | platia 10 minút z aplikácie, 15 z terminálu správcu; deň po skončení platnosti aj po vydaní ich zmaže každý beh kroku 15-aplikacia, služba aplikácie mazať nesmie a použitú pozvánku už nezmení | nie |
| Kódy na prípravu nového tabletu, len ich odtlačky a kedy sa použili | `aplikacia_priprava` | domácnosti | platia raz a 2 hodiny; vypršané zmaže vydanie ďalšieho kódu, služba aplikácie ich len označí za použité | nie |
| Voľba správcu, či sa spoločný tablet zobúdza pohybom, a jej poradie | `aplikacia_zariadenia` (stĺpce `zobudenie`, `zobudenie_zmena`) | domácnosti | do ďalšej voľby správcu; po odvolaní súhlasu `tablet_zobudenie` sa vypne. Obraz z kamery tablet neukladá ani neposiela | nie |
| Kto pozval zariadenie a ktorým členom už odišlo oznámenie | `aplikacia_zariadenia` | domácnosti | do potvrdenia odoslania všetkým adresátom | nie |
| Odtlačok kľúča behu na pozadí v jednom telefóne člena | `aplikacia_zariadenia` (stĺpec `pozadie`) | člena | do vypnutia, zapnutia v inom telefóne alebo odhlásenia telefónu | nie |
| Priame správy, odtlačok kľúča telefónu a číslo potvrdenej správy | `aplikacia_odbery`, `aplikacia_spravy` | člena | do vypnutia odberu, správy do potvrdenia, najviac deň a 200 správ na člena | nie |
| Zdieľanie polohy, výber divákov, značka obdobia, posledný bod s presnosťou a voliteľná trasa | `aplikacia_poloha`, `aplikacia_divaci`, `aplikacia_trasa` | člena a vybraných dospelých divákov, za dieťa rozhoduje správca; stálych príjemcov ani iných čitateľov niet | do vypnutia alebo konca zdieľania, predvolene deň, najviac 365 dní; vypnutie vymaže všetky body. História predvolene 0 dní, najviac 30 dní | nie |
| Priebeh domu po súhlase celej domácnosti, písané otázky, odpovede, výsledky a vety z hlasových jednotiek | `aplikacia_priebeh` | dospelí v osobnej aplikácii, vety z miest prístupných hosťom iba správca | 30 dní, po vypnutí súhlasu `priebeh` sa vymaže celý | nie |
| Zvuk a prepis z mikrofónu aplikácie, snímky kamier | iba počas požiadavky v pamäti servera aplikácie | oprávneného člena | neukladajú sa ani do priebehu | nie |
| Známe hlásenie údržby, kto a kedy ho stíšil | `aplikacia_tiche` | domácnosti | do obnovenia hlásenia alebo po hodine bez poruchy, najviac 200 hlásení | nie |
| Účty portálu, pripravené | `portal_ucty`, `portal_zariadenia` | člena | kým účet nezrušíte | áno, bez všetkého, čím sa prihlasuje |
| Staré prihlásenia do portálu, pripravené | `portal_stare_tokeny` | člena | kým platia | nie |
| Všeobecné texty na rozhovor, pripravené | `filo_osobnost`, `filo_dielo`, `filo_mapa`, `filo_myslienka`, `filo_vyrok` | nikoho z domácnosti | natrvalo | nie |
| Technické záznamy | `rd_schema`, `ha_file_locks` | nikoho | verzia databázy natrvalo; zámok je pripravený, zatiaľ prázdny | nie |
| Heslá a kľúče | trezor: `trezor_domov`, `trezor_domov_historia`, `trezor_domov_audit`; kľúč k nemu `/etc/kardea-trezor/kluc`; za behu `/run/kardea/trezor/` | domácnosti | staré hodnoty ostávajú zašifrované | len mená |
| Vlastné moduly | `/opt/kardea/doplnky/` | domácnosti | kým ich nezmažete; staršie verzie sú tam v Gite | áno, textové súbory do 2 MB, bez histórie |
| Návrhy agenta | `/var/lib/redimo-navrhy/` | domácnosti | samy sa nemažú | áno |
| Balíky z vlastných modulov pre Redimo | `/var/lib/kardea/baliky/` | domácnosti | samy sa nemažú | nie, vznikli z vlastných modulov |
| Nastavenie podpory a siete, zapnutá vetva | `/etc/kardea/kanal.json`, `/etc/redimo-domov/siet/`, `/var/lib/redimo-siet/stav.json`, `/var/lib/redimo-vetva/` | domácnosti | kým to nezmeníte | áno, z vetvy len jej popis |
| Čo vám dom robí zle, pripravené: deň, druh trápenia, modul a počet, bez mien, miestností, časov a viet | `/var/lib/kardea/pohodlie.json` | domácnosti | 30 dní, vypnutím merania sa zmaže hneď | áno |
| Vety, ktorým dom nerozumel ani on, ani AI: text, izba, kedy a koľkokrát, nikdy zvuk; vzory naučených viet pre sieť, kým nečakajú na vaše schválenie v sieti | `/var/lib/kardea/ucenie.json` na stroji `mozog`, snímač v Home Assistante obsahuje iba počet | domácnosti | najviac 200 viet a 30 dní od posledného výskytu, vypnutím modulu `ucenie` sa čakajúce vety aj vzory zmažú | áno |
| Naučené vety | doplnok `/opt/kardea/doplnky/naucene/` | domácnosti | kým ich nevrátite alebo nezmažete | áno, ako vlastné moduly |
| Pripojené služby v domácej sieti: adresa, odtlačok kľúča, čo vedia a čo im správca dovolil | `/etc/kardea/sluzby.json`, `/var/lib/redimo-sluzby/`; ich kľúče sú v trezore | domácnosti | kým službu neodoberiete | nie, vypíše ich `bin/domov sluzba stav` |
| Príchod a odchod po súhlase domácnosti a dospelého člena, telefón, odtlačok hlásiaceho kľúča alebo verejný kľúč, poradie a posledný stav bez polohy a názvu siete | `/var/lib/redimo-app/pritomnost.json` a `device_tracker.redimo_domov_telefon_…` v Home Assistante | člena | len posledný príchod a odchod, po vypnutí, strate členstva alebo odhlásení sa zmažú aj z histórie sledovača, do potvrdenia ostáva číslo člena na opakovanie vymazania | len vlastné údaje bez kľúča a poradia |
| Pomocné stavy služieb | `/var/lib/kardea/*.json`, `/var/lib/redimo-skupina/`, `/var/lib/redimo-clenovia/`, `/var/lib/redimo-app/` okrem `budiky.json` a `pritomnost.json`, `/var/lib/redimo-app-cert/`, `/opt/kardea/litellm/config.yaml` | domácnosti | prepisujú sa | nie, dom si ich vyrobí znova |
| Nastavenie inštalácie a aktualizácií, výsledky kontrol a skúšok, prístupy k počítaču, ktoré ste potvrdili | počítač: `/etc/redimo-domov/`, `/var/lib/redimo-domov/` | domácnosti | kým sa neprepíšu; zoznam všetkých aktualizácií sa nevedie | áno; doklad o odovzdaní a kartičku pre hostí už máte |
| Kedy ste si údaje vybrali: čas, celá domácnosť alebo jedna osoba, počet záznamov | počítač: `/var/lib/redimo-domov/vypisy.jsonl` | domácnosti | natrvalo | áno |
| Samotné výpisy | počítač: `/var/lib/redimo-domov/udaje/` | toho, o kom sú | sedem dní | nie |
| Poznámky agenta | stroj `agenti`: `/home/agent/domov/POZNAMKY.md` | domácnosti | kým ich nezmaže | áno |
| Podklady, prihlásenie a rozhovory agenta | stroj `agenti`: `/home/agent/` a účet AI, v ktorom je prihlásený | toho, kto je prihlásený | podľa nástroja a poskytovateľa AI | nie |
| Riešenia z iných domácností, ktoré sa skúšajú | stroj `agenti`: `/var/lib/kardea-skusobna/` | ich autorov | kým skúšobňu nevypnete | nie, nie sú to údaje domácnosti |
| Nastavenia modulov v Home Assistante | pomocníci `input_….redimo_domov_…` | domácnosti | kým ich nezmeníte | áno |
| Čo ste vypli len na dnes („dnes nezhasínaj“), bez toho, kto to povedal; nikam neodchádza | Home Assistant: `input_text.redimo_domov_vypnute_dnes` | domácnosti | do štvrtej ráno, potom už neplatí | nie |
| História a merania zariadení, denník, poloha ľudí a to, či je ešte niekto hore | Home Assistant: História, Energia, Aktivita, Ľudia | domácnosti, poloha človeka | história zvyčajne desať dní, merania natrvalo | nie, prehľad povie, kde sú |
| Kto potvrdil zámok, bránu a alarm; kópia zoznamu členov | Home Assistant: `.storage/redimo_domov`, `.storage/redimo_domov_clenovia` | domácnosti | posledných 200 žiadostí | nie |
| Ktoré nové zariadenia čakajú na miestnosť a ktoré ste odmietli | Home Assistant: `.storage/redimo_domov_nove` | domácnosti | samo sa nemaže, sú to len čísla a mená zariadení | nie |
| Z čoho sa skladá súhrn dňa pre rozhovor: kalendáre, počasie a ľudia z profilu | Home Assistant: `.storage/redimo_domov_dnes` | domácnosti | kým platí súhlas | nie, je to výber z profilu |
| Čo stráži dohľad: slabé a míňajúce sa batérie (hodnota raz denne), koľkokrát a ako dlho zariadenie vypadlo, stav vodomera a nočná spotreba elektriny za 14 nocí; nikam neodchádzajú | atribúty `sensor.redimo_domov_dohlad` v Home Assistante | domácnosti | batérie do výmeny, výpadky týždeň, ostatné kým platí | nie |
| Telefón člena v domácej sieti, len keď si to člen sám zapol: MAC, posledná adresa, kedy sa ozval naposledy a posledný stav (doma, preč, neisté); iné zariadenia siete sa neukladajú | `/var/lib/kardea/pritomnost.json` na stroji `mozog` | člena | len posledný stav, prepisuje sa každú minútu; zrušením výberu zmizne pri najbližšom behu, vypnutím modulu `pritomnost` sa súbor zmaže | nie |
| Ktoré zariadenie si člen vybral ako telefón v domácej sieti: jeho adresa v domácej sieti a posledný stav; ten je aj v `device_tracker.redimo_domov_pritomnost_…` pri osobe člena | Home Assistant: `.storage/redimo_domov_pritomnost` | člena | kým člen výber nezruší v nastaveniach Redimo Domov, Môj telefón v domácej sieti; stav zmizne aj s vypnutím modulu `pritomnost`, v histórii Home Assistanta ostane zvyčajne desať dní ako pri každej polohe | nie, prehľad povie, kde sú |
| Poplachy, ktoré práve hlási dohľad, a skončené poplachy, o ktorých ešte neprišla správa (najviac 20, ďalšie len počtom) | Home Assistant: atribúty `sensor.redimo_domov_dohlad` | domácnosti | kým poplach trvá, skončené poplachy do správy o konci posledného poplachu; v histórii Home Assistanta zvyčajne desať dní | nie, prehľad povie, kde sú |
| Čo dom dnes urobil sám, čo na ňom nejde a čo našla nočná kontrola a denná stráž počítača | Home Assistant: stav `sensor.redimo_domov_samokontrola`, nálezy aj `/var/lib/kardea/kontrola.json` a `/var/lib/kardea/straz-pocitaca.json` na stroji `mozog` | domácnosti | deň, v histórii Home Assistanta zvyčajne desať | nie, prehľad povie, kde sú |
| Čo stráži denná stráž počítača: voľné miesto na diskoch raz za hodinu za posledný deň, trvajúce príčiny, kedy nešiel internet; bez obsahu diskov a bez ľudí | počítač: `/var/lib/redimo-domov/straz.json` | domácnosti | voľné miesto 26 hodín, výpadky internetu do konca dňa, príčiny do nápravy | nie, sú to len čísla o počítači |
| Snímky z kamier z verzie 2026.12.1 (nové nevznikajú) | Home Assistant: `/media/redimo_domov/kamery` | domácnosti | po aktualizácii sa hneď prepíšu prázdnym obrázkom | nie, prehľad povie, kde sú |
| Záznamy z kamier, hudba | Home Assistant: Médiá, prípadne Frigate | domácnosti | podľa vášho nastavenia | nie, prehľad povie, kde sú |
| Predošlé súbory Redima v Home Assistante | `/config/.redimo_domov_zalohy/` | domácnosti | posledných desať zmien | nie |
| Zálohy strojov a snímky pred aktualizáciou | Proxmox, úložisko zo [ZALOHY.md](ZALOHY.md) | domácnosti | ak ste si neurčili inak, 7 denných, 4 týždenné a 3 mesačné; snímka deň | nie, sú v nich aj heslá |
| Záznamy programov | `journalctl` na počítači a strojoch | domácnosti | kým je na ne miesto | nie, obsah pamäte ani správ do nich programy nepíšu |

**Či ide internet,** zisťuje denná stráž počítača každých päť minút otázkou na úvodnú stránku deb.debian.org, a keď neodpovie,
aj www.home-assistant.io. Tie uvidia internetovú adresu domácnosti, nič iné z domu neodíde. Robí to len so súhlasom
`straz_internet`; bez neho sa nepýta nikoho a o výpadkoch internetu nehovorí, ostatné stráži ďalej.

## Otázky v telefóne

Po zapnutí samokontroly dom zbiera záznamy pre otázky ako „Koľkokrát sa dnes pralo?“.
Deň sa začína o 4.00. Chýbajúci záznam nemusí znamenať, že sa nič nestalo.
Presný čas vidí iba oprávnený dospelý v telefóne.

Po súhlase s vyhodnotením hlasu sa vlastník môže v telefóne opýtať „Ako mi rozumieš?“
alebo „Ako včera fungoval hlas?“. Prehľad je spoločný pre celý dom.
Na otázku „Čo sme riešili?“ si dom po osobitnom súhlase pamätá iba poslednú rozpoznanú
tému daného člena. Ako si prevziať súkromnú správu, vysvetľuje [návod na odkazy](../jadro/moduly/odkazy/NAVOD.md).

## Súhlasy podľa tém

`bin/domov suhlasy` ukáže stav povolení domácnosti. V téme, napríklad `bin/domov suhlasy denniky`, si pred voľbou
prečítate, čo sa ukladá a ako údaje odstrániť. Priebeh s vetami vyžaduje súhlas celej domácnosti.
Denník zmien zariadení neukladá rozhovory a má vlastný súhlas. Odvolanie zastaví ďalšie použitie a vypne aj závislé
voľby. Staršie kópie v zálohách zostávajú do ich vypršania. Údaje už odoslané poskytovateľovi vymaže len on.

## Čo dostane účet AI
Platí to, len keď ste si účet AI pripojili. Pri zapnutom rozpoznávaní cudzej reči môže AI vidieť aj vetu, ktorú by inak vybavil dom sám.

| Čo | Kedy |
|---|---|
| zvuk povelu po oslovení jednotky | len so súhlasom `prepis_uctom`; bez neho prepisuje dom sám a zvuk ostáva doma |
| prepis vety pri posudzovaní cudzej reči vrátane reči iných ľudí | len so súhlasom `mlcanie` a pri zapnutej voľbe Mlčať pri cudzej reči |
| prepis pokračovania a predošlá odpoveď domu v tej istej izbe | len so súhlasom `pocuvanie_po_odpovedi` na zapnutej jednotke s miestnym prepisom |
| veta, ktorej dom sám nerozumie, a celý ten rozhovor | vždy |
| meno domácnosti a oslovenia ľudí, zariadenia ponúknuté hlasu s ich menami a miestnosťami | v každom rozhovore |
| stav zariadenia alebo zapamätaná veta, ktorú si AI vypýta nástrojom | keď sa na to pýtate |
| súhrn dňa | len so súhlasom `rozhovor_dnes` a kým je zapnuté Rozhovor vie o dnešku |
| vety, ktorým dom nerozumel, s počtom, bez izby a času; veta s menom človeka, heslom alebo telefónom sa vynechá. Dostane ich účet, v ktorom je prihlásený agent domácnosti | len so súhlasom `ucenie_agent`, keď agent stiahne podklady; naučené vety vidí agent v Gite doplnkov ako každý doplnok |
| text každej odpovede a každého hlásenia, aby ho povedal prirodzeným hlasom; dostane ho účet Google, a keď ho nemáte, účet Mistral | len so súhlasom `prirodzeny_hlas` a kým je vybraný iný hlas než miestny; nebezpečenstvo hlási miestny |
| prosba o tri mená pre asistentku; pri inštalácii ide sama, na povel hlasom ako bežný rozhovor | keď si má asistentka meno vybrať sama |
| slovo „Ahoj.“ | keď inštalácia skúša, či účet odpovedá, a raz za hodinu, ak ste v Samokontrole zapli skúšku rozhovoru |
| text každej zapamätanej vety a každá otázka na pamäť, na výpočet podkladu na hľadanie podľa významu; dostane ich účet, ktorý má model na pamäť | len so súhlasom `pamat_vyznam`; vety po jednej dávke, najviac 200 denne, a každú znova len po jej oprave |
| ktoré služby AI má domácnosť pripojené a ako sú na tom s limitmi, bez kľúčov a účtov. Dostane to účet, v ktorom je prihlásený agent domácnosti | keď agent stiahne podklady |

Google podľa svojho cenníka používa texty a nahrávky z bezplatnej úrovne na zlepšovanie svojich služieb, z platenej nie. Zapnite
si preto platenú. Pri hlase a prepise mu dom dáva pokyn, aby si ich neukladal.

**Počúvanie po odpovedi** je vypnuté. Na stránke Domov po súhlase zapnite Mlčať pri cudzej reči a vyberte izbu.
Verziu jednotky zadajte až po overení, že pri počúvaní svieti, po odpovedi rozlíši nové oslovenie od pokračovania
a sama včas zatvorí mikrofón. Pri pochybnostiach nechajte pole prázdne. Pri zmene verzie treba podporu overiť znova.
Zaraďte všetky televízory a reproduktory do Home Assistanta. Ak stav prehrávačov nie je istý, treba nové oslovenie.
Pri prepise cez účet AI môže odísť aj zvuk iných ľudí po náhodnom oslovení. Pokračovanie bez oslovenia je pri tomto prepise
vypnuté. Aj keď dom mlčí a cudziu vetu nepridá do histórie rozhovoru, poskytovateľ AI už mohol dostať jej text.

Pri voľbe `ina_izba` si dom na 30 sekúnd podrží len druh verejnej otázky o kurze alebo počte obyvateľov.
V druhej izbe ho oslovte a doplňte menu alebo krajinu. Pôvodnú odpoveď ani osobné údaje do inej izby neprenesie.

**Hľadanie v pamäti podľa významu.** Účet AI z vety vyráta rad čísel a vráti ho. Tie čísla sú v Qdrante na stroji `mozog` spolu
s číslom vety, text vety v ňom nie je. Poskytovateľ pri tom vidí celý text vety vrátane mien, ktoré obsahuje, a môže si ho
ponechať podľa svojich podmienok. Vypnete to príkazom `bin/domov suhlas pamat_vyznam nie`; prejaví sa po kroku `09-moduly`, ktorý
príkaz spustí sám. Potom už nič neodíde, pamäť hľadá len podľa slov a spočítané podklady ostanú doma. Bez súhlasu, bez účtu
s modelom na pamäť a bez internetu hľadá pamäť podľa slov. Na výpočet nikdy neodíde, čo pamäť odmietla uložiť, teda heslá, kódy,
čísla kariet ani rodné čísla.

**Zmazaná veta** zmizne z databázy hneď a z Qdrantu tiež; keď Qdrant práve neodpovedá, zmaže ju najneskôr o štvrť hodiny upratanie,
aj bez súhlasu. Zálohy databázy pre domácu skupinu ju potom už neobsahujú. V nočných zálohách celých strojov v Proxmoxe ostáva
staršia kópia, kým sa podľa ich lehoty nezmaže, a zmazané miesto na disku stroja sa prepíše až časom.

**V súhrne dňa je** deň a sviatok, počasie, názvy a časy udalostí zo spoločného kalendára na dnes a zajtra a otvorené dvere a
okná. Keď sa člen domácnosti pýta zo svojho telefónu, aj kto je doma, nikdy však kde je, a najviac päť zapamätaných viet, ktoré
súvisia s otázkou. Osobné kalendáre ani opis a miesto udalosti v ňom nie sú nikdy.

- Pridá sa raz, na začiatku rozhovoru, a len k otázke človeka. Iný program, ktorý používa rozhranie Assist, ho nedostane.
- Kto sa pýta z telefónu, dostane len to, čo smie vidieť ([CLENOVIA.md](CLENOVIA.md)). Hlasová jednotka nevie, kto hovorí.
  Ľudí ani zapamätané vety preto pri nej súhrn nenesie, a hosťovi nikdy.
- Vypnete ho vetou „vypni súhrn dňa“, na stránke Domov alebo príkazom `bin/domov suhlas rozhovor_dnes nie`. Platí to hneď.

## Čo dostane sieť domácností
Platí to, len keď ste sa do siete pripojili a súhlasili s ňou. Zatiaľ sa do nej vstupuje len na pozvánku. Kým sa nepripojíte, do siete nič
neodchádza.

| Čo | Komu | Kedy |
|---|---|---|
| otázka, odpoveď, skúsenosť, riešenie, hodnotenie a posudok | všetkým domácnostiam v sieti a Redimu | až keď presné znenie schválite vo svojom termináli |
| vzor naučenej vety bez mien, izieb, prezývok a čísel, napríklad „nalej {spotrebič}“ a čo znamená | všetkým domácnostiam v sieti a Redimu | dom ho pripraví, až keď schválite naučenie vety, a odíde, až keď schválite aj jeho presné znenie vo svojom termináli |
| kód vášho domu s jeho preukazom do siete, potvrdenie, čo už má od ostatných, a kópie ich správ | domácnostiam, s ktorými sa dom spája, a Redimu | samo, bez vášho textu |
| správa „žijem“, podpis denného súhrnu a hlas podľa pravidiel | domácnostiam v sieti a Redimu | samo, len keď Redimo uzná váš dom za vhodný do rady siete; vypnúť sa to dá zvlášť |
| internetová adresa domu a s ktorými domami sa spája | serverom, cez ktoré sa dom pripája; dnes ich prevádzkuje len Redimo. Pri bežnom pripojení adresu neukladajú, pri nepodarenom alebo odmietnutom sa môže s časom zapísať do bezpečnostného záznamu najviac na tri týždne a v zašifrovaných zálohách ostať najviac 85 dní | pri každom spojení |

Program text zastaví, keď v ňom spozná meno z vášho domu, telefón, e-mail alebo súradnice. Prezývku, ulicu, cudzie meno, heslo
v bežnej vete ani to, že ste odcestovali, spoznať nemusí. Znenie si preto pred schválením vždy prečítajte.

Čo z domu už odišlo, to výpis ani vypnutie počítača nevráti: správy, ktoré ste schválili, má aj Redimo, texty do siete majú aj
ostatné domácnosti, údaje pre skupinu jej domy a rozhovory poskytovateľ AI, ktorého účet domácnosť používa.

## Pre toho, kto mení program
- Zber je v `jadro/kardea/bin/kardea_udaje.py`, archív a prehľad v `rd/udaje.py`, stránka na otvorenie v `rd/vypis.html`.
- **Nová tabuľka** patrí do `TABULKY` (ide do výpisu) alebo do `MIMO` (nejde, s dôvodom) a do tabuľky vyššie. Bez toho neprejde
  `testy/test_udaje.py`. Stĺpec s heslom, kľúčom alebo odtlačkom vymenujte v `bez`.
- Údaj o človeku má mať stĺpec alebo pole `osoba` s jeho id alebo číslom, inak ho výpis jedného človeka nenájde.
- Nové miesto mimo databázy doplňte do `SUBORY` a do tabuľky vyššie.
- Pracovná kópia je len v pamäti programov, na disk ide až hotový súbor. Text chyby sa nikam nevypisuje, len jej druh.
- Zašifrovaný výpis: AES-256-GCM, kľúč PBKDF2-HMAC-SHA256 z hesla bez pomlčiek, 600 000 kôl, soľ 16 bajtov, `iv` 12 bajtov,
  overovací kód na konci údajov. `sol`, `iv` a údaje sú v stránke v base64, otvoriť sa teda dajú aj bez nej.

Číslo člena pri vete je osobné. Zánik členstva ukončí prístup. Prevod účtu na iného člena
mu neposkytne predošlé vety. Osobné vety ostávajú do výmazu v oddelenej tabuľke. Pred odchodom ich
môže zmazať člen, po odchode môže správca počítača odstrániť jednotlivé vety podľa čísla.
Skupina číta len spoločnú tabuľku. Návrat samotných programov osobné vety nesprístupní. Spoločný výpis uvádza iba počet osobných viet bez ich obsahu a bez rozpisu podľa členov.
Vo vlastnom výpise dostanete svoje vety podľa čísla člena, aj keď v texte nie je vaše meno.
Ak sa veta týka aj iného človeka, výpis ju môže vynechať na ochranu jeho súkromia. Pri výpočte významu sa so súhlasom
každú štvrťhodinu posielajú poskytovateľovi aj uložené vety. Počet pokusov podľa dňa zostáva bez textu
a účtu v tabuľke `pokusy` v lokálnom súbore `denne.sqlite3` mimo výpisu aj po zmene alebo vymazaní vety. Obnovenie staršej kópie
počítadla nesmie obnoviť platený limit. Pred opätovným zapnutím treba zachovať vyšší počet za aktuálny deň.

### Hlásenie mimo domácej siete

Bez súhlasu `pritomnost_aplikacia` a zapnutia v telefóne dom hlásenia neprijíma. Ak je v profile pri členovi jeho osoba z Home Assistanta, stav využije aj modul odchod.
Voliteľný vstup `redimo-domov-pozadie.socket` je vypnutý. Po jeho povolení správcom a reštarte služby aplikácie prijíma na porte 8443 cez TLS iba POST /app/pozadie/stav, GET /app/pozadie/prud
a POST /app/pozadie/poloha, a to len kým domácnosť dovolila aspoň jedno z `pritomnost_aplikacia`, `pozadie_spravy` a `poloha`.
Telefón musí poznať vzdialenú adresu a overiť odtlačok z pozvánky. Pripojenie musí zachovať zdrojovú adresu, nepoužívajte prepisujúci proxy server.
Bez tejto cesty dom počas neprítomnosti vidí len ticho.

## Denník a kalendáre v telefóne

Denník na 30 dní je vypnutý. Zapne ho `bin/domov suhlas dennik_30_dni ano` s modulom Samokontrola.
V telefóne ho nájdete v prehľade dňa, ak smiete vidieť prítomnosť ľudí. Čas a miestnosť si môžete vybrať.
Príkaz `bin/domov suhlas dennik_30_dni nie` zastaví ukladanie a server aplikácie po načítaní zmeny vymaže archív.
Dnešný súhrn v Home Assistante zostane. Počas výpadku spojenia sa zmeny do archívu nedoplnia.

Správca počítača uvidí cez `bin/domov zmeny` posledných 200 zmien tohto domu. Pri príkazoch z konzoly je uvedený
správca, pri členstvách číslo podpisujúceho člena. Pri zariadeniach uvidí číslo zariadenia a pri pridaní aj číslo člena
alebo označenie tabletu. Heslá, kľúče ani obsah profilu sa do prehľadu neukladajú.

V spoločnom kalendári označte súkromnú udalosť slovom „súkromné“ v názve. Pred návštevou zapnite „Máme hostí“.
Osobný kalendár patrí do poľa `kalendar` pri jednej osobe v `domacnost.json`, napríklad `calendar.vzor_osobny`.
Po `bin/domov suhlas osobny_kalendar ano` si ho člen sám zapne alebo vypne v prehľade dňa na svojom telefóne.
Spoločný tablet ani hlas ho nedostanú. Iný dom v skupine potrebuje aj potvrdenie prepojenia v oboch domoch.
Pôvodné udalosti zostávajú u poskytovateľa kalendára a v Home Assistante, kde má správca prístup k zdroju.
