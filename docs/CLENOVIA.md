# Ľudia a ich domácnosti

Verzia 1.1 z 24. 12. 2026. Hotové sú pravidlá a listiny (`jadro/siet/clenstvo.py`), ich potvrdenie v aplikácii Home Assistant, formuláre
a vynútenie práv (`jadro/siet/clenovia.py`, integrácia `redimo_domov`). Stránka na prihlásenie prístupovým kľúčom ešte nie je. Na
skutočnom telefóne to ešte neskúšal nikto. Sieť domácností a výmenu v domácej skupine opisuje [SIET.md](SIET.md).

## O čo ide
Jeden človek môže spravovať viac domácností, v iných byť len členom a medzi nimi si prepínať. Každý vidí iba svoje. Nepotrebuje na to
účet u nikoho: práva mu dáva podpísaná listina, ktorú si domácnosť overí sama, aj bez internetu. Zmenu potvrdí v aplikácii Home Assistant
vo svojom telefóne, vlastnú internetovú adresu domácnosť nepotrebuje.

| Slovo | Význam |
|---|---|
| domácnosť | ľudia, izby a zariadenia pod jedným stálym číslom `d_…`; nie je to počítač |
| uzol | počítač s Redimo Domov; môže na ňom byť viac domácností, ich údaje sú oddelené |
| listina | krátky podpísaný záznam, ktorý človek potvrdil vo svojom telefóne |
| kľúč domu | kľúč človeka, ktorý drží počítač domu; podpíše len to, čo ten človek práve potvrdil v aplikácii Home Assistant |
| prístupový kľúč | kľúč v telefóne alebo počítači človeka, odomyká ho odtlačok prsta alebo tvár; treba naň vlastnú internetovú adresu |
| reťaz | všetky listiny domácnosti od zakladacej, každá nadväzuje na predošlú |
| správca | úloha `vlastnik`; upravuje dom, opravuje a spravuje členov |
| zakladateľ | správca, ktorého nemôže nikto iný odobrať; vždy práve jeden |
| obnovovací kód domácnosti | papierový kód pre prípad, že sa správca nevie prihlásiť; obnovovací kód trezora ([ZALOHY.md](ZALOHY.md)) a obnovovací kód uzla ([SIET.md](SIET.md)) sú iné veci |

## Čo sa preberá z Jami a čo je iné
[Jami](https://jami.net) je program na hovory bez servera. Preberáme z neho, že totožnosť je kľúč človeka a nie účet, že ďalšie zariadenie
pridá zariadenie, ktoré už človek má, a že spoločný priestor je reťaz podpísaných zmien, ktorú má každý.

| V Jami | Tu | Prečo |
|---|---|---|
| vlastná aplikácia drží kľúč v súbore | kľúč domu a potvrdenie v aplikácii Home Assistant, alebo prístupový kľúč telefónu | funguje hneď po inštalácii; prístupový kľúč sa navyše nedá skopírovať |
| kto stratí všetky zariadenia aj zálohu, príde o totožnosť | nová pozvánka od správcu alebo obnovovací kód | v rodine sa telefóny strácajú |
| účastníci sú si skoro rovní | úlohy, miestnosti, čas a jednotlivé práva | dieťa, hosť a technik nemajú robiť to isté |
| súbežné zmeny sa spájajú na každom zariadení | poradie určuje uzol, kde domácnosť beží | o zámku má v jednej chvíli platiť jedna odpoveď |

Cena za to: s domácnosťou sa dá hovoriť, len keď jej uzol žije. Ostatné domácnosti tým nie sú dotknuté.

## Ako sa zmena potvrdí
1. Správca otvorí v Home Assistante Nastavenia, Zariadenia a služby, Redimo Domov, Nastaviť. Zmenu tam len vyplní.
2. Stroj `mozog` ju pripraví a preverí. Čo by pravidlá nedovolili, to povie hneď a do telefónu nepošle nič.
3. Správcovi, ktorý formulár vyplnil, príde upozornenie s jednou vetou o tom, čo sa zmení. Platí 5 minút a na jeden raz.
4. Až po potvrdení podpíše kľúč domu presne to znenie, ktoré bolo vo vete, a zmena platí. Reštart žiadosť zruší. O každej zmene sa dozvedia
   aj ostatní správcovia.

Rovnako sa potvrdzuje domáca skupina: jej založenie, vstup, ďalší dom, odchod aj to, že domácnosť beží na novom počítači. Žiadosť, ktorú
nezačal formulár, ale príkaz alebo druhý dom, príde do telefónu sama všetkým správcom a stačí jeden. Počká aj na správcu, ktorý sa v aplikácii
ešte neprihlásil. Zamietnutá skončí, len potvrdenie nového počítača ostane vo formulári v časti Čaká na potvrdenie.

**Telefón na potvrdzovanie.** Prvé zariadenie, na ktorom človek potvrdí zmenu členov alebo skupiny, si dom zapamätá. Odvtedy žiadosti
chodia len naň. Ďalší telefón si vo formulári pridá správca potvrdením na tom doterajšom. Kto oň príde, tomu ho správca zabudne: všetky jeho prihlásenia skončia a zapamätá sa
nový. Zakladateľovi pomôže len obnovovací kód: v konzole stroja `mozog` zadá `domov-clenovia obnov`.

### Čo by sa podarilo dieťaťu, hosťovi a zlodejovi
| Kto | Čo skúsi | Čo sa stane |
|---|---|---|
| dieťa, hosť | otvorí formulár členov | bez správcu v Home Assistante ho neuvidí; so správcom ho formulár odmietne a nikoho nevyruší |
| dieťa | povie do svojho telefónu „odomkni“ | dom odmietne, rodičom nič nepríde |
| dieťa | vezme rodičovi odomknutý telefón | potvrdí čokoľvek ako rodič; ostatní správcovia sa to dozvedia |
| zlodej s odomknutým tabletom, kde je účet dospelého | zmeniť členov, skupinu alebo kód | formulár neuvidí; zariadenia však ovláda, odomkne aj dvere |
| zlodej s odomknutým tabletom, kde je účet správcu | to isté | formulár vyplní, žiadosť však príde len na zapamätaný telefón správcu; v Home Assistante smie všetko |

- **Tablet na stene nikdy neprihlasujte účtom dospelého ani správcu.** Založte mu vlastný účet a pridajte ho ako člena s úlohou Dieťa a so
  všetkými miestnosťami: svetlá z neho zapnete, dvere neodomkne nikto a kamery na ňom nie sú.
- Prvý raz potvrdzujte na telefóne, nie na spoločnom tablete, inak si dom zapamätá ten.
- Odomknutý telefón správcu je ako jeho podpis.

### Čo kľúč domu nezaručí
- **Kto ovládne počítač domu, vie v tom dome konať za ľudí, ktorí majú len kľúč domu.** Platí to pre stroj `mozog` aj pre správcu Home Assistanta,
  ktorý vie programovať: nainštaluje si doplnok, prepíše súbory alebo sa vydá za zapamätaný telefón.
- **Do iných domov skupiny sa tým nedostane:** kľúč tam neplatí. Dozvie sa však, čo si domy vymieňajú, a vie druhému domu poslať obyčajný povel,
  napríklad zasvietiť, v mene človeka, ktorý patrí do oboch.
- **Keď je to dom, ktorý je v skupine najdlhšie, vie do nej pridať ďalší dom alebo iný odobrať.** O ňom samom rozhoduje správca ďalšieho domu.
- **Kto má prístupový kľúč, za toho počítač domu nekoná.** Keď si ho človek pridá, jeho kľúč domu sa skončí a vráti sa len obnovovacím kódom.
- Kľúče domu sa odvodia z jedného tajomstva v trezore. V zálohe pre iné domy nie sú, preto nový počítač najprv potrebuje papierový kód.
- Keď domácnosť presťahujete aj s trezorom, starý počítač jej kľúče domu pozná ďalej. Skôr než ho dáte z ruky, trezor na ňom zmažte.

## Kto čo smie
| Právo | Čo to je | vlastnik | dospely | dieta | host | technik |
|---|---|---|---|---|---|---|
| `ovladat` | svetlá, rolety, hudba | áno | áno | len jeho miestnosti | nie | nie |
| `vidiet` | stav domu | áno | áno | len jeho miestnosti | áno | áno, bez údajov o ľuďoch |
| `kurenie` | teplota | áno | áno | nikdy | nie | nie |
| `kamery` | obraz z kamier | áno | áno | nikdy | nie | nikdy |
| `budik` | vlastný budík | áno | áno | áno | nie | nie |
| `citlive` | zámok, brána, alarm, ohrievač; vždy s potvrdením na telefóne | áno | áno | nikdy | nie | nikdy |
| `zariadenia` | pridať a nastaviť zariadenie | áno | nie | nikdy | nie | áno |
| `plan`, `rutiny` | plán domu, rutiny | áno | nie | nie | nie | nie |
| `dom` | nastavenie a opravy domu | áno | nie | nikdy | nie | len opravy |
| `clenovia` | spravovať ľudí | áno | nikdy | nikdy | nikdy | nikdy |
| `skupina` | pridať dom do skupiny, odísť z nej | áno | nikdy | nikdy | nikdy | nikdy |
| `vymaz` | zmazať domácnosť | áno | nikdy | nikdy | nikdy | nikdy |

- Kde je „nie“, dovoľuje listina právo jednotlivo pridať, kde je „áno“, odobrať. „Nikdy“ sa pridať nedá. Formulár jednotlivé práva
  zatiaľ meniť nevie, mení len úlohu, miestnosti a koniec.
- Členovi sa dajú určiť miestnosti a čas od do. Hosť a technik musia mať koniec. Dieťa bez určených miestností neovláda nič.
- Správca má vždy všetko a bez konca. Kto má mať menej, dostane inú úlohu. Dohodnuté členstvo správcu platí, až keď ho nový správca
  prijme, dovtedy má práva dospelého.
- **Pozastavený člen** nemá nijaké právo. Záznam o ňom aj jeho kľúč ostávajú a vrátiť ho vie len správca. Pozastavený správca nič nepodpíše
  a posledného správcu ani zakladateľa pozastaviť nejde.
- Právo sa vyhodnotí pri každej požiadavke na uzle, kde domácnosť beží. Kópia reťaze inde nič nepovolí.
- **Modul Kamery vo verzii 2026.12.2 o ľuďoch nič nehlási nikomu, ani správcovi:** žiadnu správu ani snímku o osobe vonku,
  snímku na požiadanie, hlásenie nahlas ani odpoveď na otázku „Je niekto vonku?“. Právo `kamery` na tom nič nemení. Vrátia sa
  v niektorej z ďalších verzií. Že kamera nedáva obraz, napíše modul všetkým, bez mena kamery. Obraz z kamier sa dá pozerať
  priamo v Home Assistante, čo tam kto vidí, opisuje ďalšia časť.
- **Osobné veci človeka** (kalendár, budík, čo o ňom dom vie, zoznam jeho domácností) vidí len on, správca nie. Nie je to medzi právami,
  lebo sa to nedá udeliť. Pred tým, kto má v rukách samotný počítač a jeho disk, ich však program neochráni.

## Čo práva znamenajú v Home Assistante
Účet, ktorý patrí členovi, dostane v Home Assistante len to, čo mu dovoľuje členstvo. Robia to vlastné oprávnenia Home Assistanta, platia preto pre
hlas z telefónu, rozhovor aj priame ťuknutie v aplikácii, a platia ďalej, aj keď stroj `mozog` nebeží.

| Člen | V Home Assistante |
|---|---|
| správca | ostáva správcom; tomu, koho urobíte správcom domácnosti, zapnite voľbu Správca v časti Ľudia |
| dospelý bez obmedzení | všetko okrem nastavení |
| dieťa | vidí a ovláda len zariadenia svojich miestností a ich budík; zámok a kúrenie v nich len vidí, kameru ani to nie |
| dospelý s miestnosťami | vidí a ovláda všetko, čo je v jeho miestnostiach |
| hosť | vidí dom okrem kamier a zoznamu pripomienok, neovláda nič |
| technik | vidí dom okrem ľudí, kamier a zoznamu pripomienok; zariadenia mu v Home Assistante nastaviť nedovolíme, musel by byť správcom všetkého |
| pred začiatkom | prihlási sa, ale zariadenia nevidí |
| pozastavený, zrušený, po konci platnosti | účet sa vypne, všetky prihlásenia hneď skončia a jeho telefóny prestanú posielať povely |

- Dospelý a správca otvoria zámok priamym ťuknutím v aplikácii hneď. Na potvrdenie čaká povel hlasom, z rozhovoru a od AI. Citlivý povel
  z iného domu skupiny sa v aplikácii zatiaľ potvrdiť nedá, preto sa nevykoná.
- Nový člen ostane prihlásený, práva sa mu zmenia hneď. Neskoršia zmena úlohy, miestností alebo práv skončí všetky jeho prihlásenia a
  prihlási sa znova.
- Zariadenie patrí do miestnosti podľa oblasti v Home Assistante. Čo oblasť nemá, dieťa nevidí.
- Slnko a počasie vidí každý prihlásený účet, aj ten, ktorý inak nevidí nič.
- Údaje ľudí vidí len ten, komu dom ukáže aj osoby: zóny (vymenúvajú, kto v nich je), všetko z telefónov a cestovné časy, kalendár aj
  ten, komu patrí jeho miestnosť. Obrázok (`image`) sa berie ako kamera, býva v ňom jej posledná snímka alebo prístup na Wi-Fi.
- Súhrn dňa pre rozhovor s AI sa skladá len z toho, čo smie vidieť účet, z ktorého otázka prišla. Kto je doma, v ňom
  hosť nedostane nikdy a zapamätané vety len ten, kto smie dom ovládať. Účet, ktorý nepatrí členovi, a hlasová jednotka ani jedno.
- Prvé prepojenie podľa profilu nikomu správcu Home Assistanta nevezme, len naň upozorní v Opravách. Vezme mu ho až zmena, ktorú správca
  domácnosti potvrdí.
- Účet, ktorý Home Assistant založil ako prvý, a účet, ktorým sa hlási stroj `mozog`, sa vypnúť nedajú. Povie to upozornenie v Opravách.

**Čo dieťa so svojím prihlásením aj tak spraviť vie** (overené v zdrojovom kóde Home Assistanta 2026.12):
- povedať to reproduktoru v izbe, ten nepozná, kto hovorí; zámky a brány aj tak čakajú na potvrdenie dospelým;
- spustiť skript alebo vlastnú automatizáciu, ktorú mu niekto dal na nástenku; krok, ktorý ovláda cudziu izbu alebo zámok, Home Assistant
  zastaví, ale príkaz mimo neho (`rest_command`, `shell_command`, správa) prejde;
- kto vie programovať, zavolá aj iné služby, ktoré nepatria zariadeniu, napríklad pošle správu do cudzieho telefónu, a keď pozná označenie
  kamery alebo zoznamu úloh, otvorí si jej obraz či jeho obsah: Home Assistant pri nich kontroluje len prihlásenie, nie oprávnenie.
  V aplikácii ich nevidí;
- stlačiť vypínač na stene alebo ovládač výrobcu, o tom dom nerozhoduje.

## Päť príbehov
**Nový člen.** Jana založí Petrovi v Home Assistante účet, vo formulári ho pridá ako dospelého a potvrdí to v telefóne. Peter sa len prihlási.
Keď má dom vlastnú adresu, môže mu namiesto toho poslať odkaz: Peter ho otvorí, priloží prst a je doma. Odkaz platí raz a najviac sedem
dní. Keď má Peter prísť až o týždeň, telefón si pripraví vopred, ale dom ho pustí až od určeného dňa.

**Dieťa.** Jana pridá Emu s jej izbou. Ema si rozsvieti u seba a nastaví svoj budík. Zámok, kamery ani kúrenie jej telefón nedá, ani keby
ju Jana chcela výnimočne pustiť: na to treba inú úlohu.

**Stratený telefón.** Kto má kľúč domu, tomu Jana vo formulári telefón zabudne a zapamätá sa nový. S prístupovým kľúčom je to takto: Peter
má aj tablet, stratený telefón preto odhlási sám a nový ním pridá. Keby tablet nemal, telefón odhlási Jana a pošle mu nový odkaz. Dom ho
pustí hneď, jeho osobné veci sa otvoria až po siedmich dňoch. Nikto sa zaňho tak nemôže potichu vydávať, ani Jana. Keď o všetko príde
Jana ako zakladateľka, použije obnovovací kód: staré zariadenia skončia a dostane nový kód.

**Domácnosť sa osamostatní.** Chata beží na počítači v byte. Rodina kúpi počítač aj na chatu, údaje sa prenesú a Jana potvrdí jednu
listinu. Byt od tej chvíle na otázky o chate neodpovedá. Chata mala od začiatku vlastnú internetovú adresu, ktorá sa len presmeruje na nový
počítač, preto členovia nerobia nič. Keby sa adresa zmenila, každý člen do 30 dní raz potvrdí na starej adrese, že je to on, lebo
prístupový kľúč patrí k adrese. Kto to nestihne, dostane novú pozvánku.

**Odovzdanie správy.** Firme pomáhal začať Adam, je jej zakladateľom. Pridá Beátu ako správkyňu a ona to prijme. Potom jej ponúkne
zakladateľstvo. Beáta ho prijme a formulár jej pritom ukáže nový obnovovací kód, starý prestane platiť. Adam potom odíde alebo ostane
napríklad ako technik do konca mesiaca. Kým Beáta neprijme, nemení sa nič a firma nikdy neostane bez správcu.

## Pravidlá
1. **Posledný správca sa nedá zrušiť** a zakladateľa nemôže nikto odobrať, znížiť mu úlohu, odhlásiť mu zariadenie ani mu poslať
   pozvánku. Zakladateľstvo odovzdá len on inému správcovi a ten ho musí prijať.
2. **Obnovovací kód má domácnosť od založenia.** Ukáže sa raz v konzole stroja `mozog` (`domov-clenovia zaloz`), nikde sa neukladá a je iný než kód
   trezora. Vráti prístup len správcovi, platí raz a hneď sa vymení. Mení ho zakladateľ, začne platiť, až keď ho odpíše a potvrdí. Keď odíde
   alebo je pozastavený iný správca, program zakladateľa vyzve kód vymeniť, lebo ho mohol poznať. Zakladateľstvo sa bez nového kódu neodovzdá.
3. **Zrušenie platí hneď,** aj keď hodiny meškajú. So zrušením končia aj kľúče a pozvánky človeka; po návrate dostane novú pozvánku.
4. **Súbeh dvoch správcov:** čo uzol prijme prvé, to platí, a druhý potvrdí svoju zmenu znova. Výnimkou je zrušenie, ktoré vyhráva
   v každom poradí: súbežné udelenie s rovnakým číslom vytlačí a správca ho musí zadať znova. Vytlačiť udelenie nesmie ten, kto
   ním o správu prišiel. Z dvoch súbežných zrušení platí prvé.
5. **Listina sa overí sama:** treba k nej len reťaz domácnosti. Zmenená, vynechaná, cudzia alebo stará neprejde.
6. **Sťahovanie:** platí umiestnenie s najvyšším číslom. Uzol, ktorý bol vtedy vypnutý, to zistí, až keď listinu dostane, preto si po každom
   spustení najprv vypýta novšiu reťaz od domov skupiny a od telefónov členov, a až potom odpovedá.
7. **Keď starý uzol už nežije,** listina sa potvrdí na novom z kópie reťaze. S prístupovým kľúčom a rovnakou adresou stačí telefón správcu. S novou
   adresou alebo s kľúčom domu treba najprv obnovovací kód: starý kľúč na novej adrese nefunguje a kľúč domu ostal v starom počítači.
8. **Účet Redimo ID** je pohodlie, nikdy podmienka. Domácnosť žiadnu adresu ani kľúč nedostáva od dodávateľa.
9. Listiny nikdy nejdú do verejného denníka siete. Mená v nich nie sú, len čísla; meno k číslu pozná iba domácnosť.

## Prepínanie
Dnes ho robí sama aplikácia Home Assistant, ktorá pozná viac domácností. Vlastná stránka, keď pribudne, sa bude držať týchto pravidiel.
Telefón si pamätá zoznam domácností človeka a poslednú známu adresu každej. S každou hovorí priamo. Keď jedna neodpovedá, označí ju
a ostatné fungujú. Stránka jednej domácnosti vie na inú len odkázať, jej údaje cez seba neprenáša. Zoznam je osobná vec: žiadna domácnosť
sa z neho nedozvie o ostatných.

## Presné tvary
Pravidlá JSON, `canonical()` a tvary kľúča Ed25519, `sol`, odtlačku a kódu uzla sú v [SIET.md](SIET.md), kapitola Presné tvary. Všetky polia
sú povinné, prázdne je `null`, neznáme pole je chyba. Čas je `RRRR-MM-DDThh:mm:ssZ` a určuje ho uzol.

| Tvar | Pravidlo |
|---|---|
| číslo domácnosti, osoby, skupiny | `d_`, `o_`, `s_` a 20 znakov z `a-z2-7` |
| miestnosť | `^[a-z0-9_]{2,24}$`, id z profilu |
| `adresa` | meno malými písmenami, prípadne `:port`; nie číselná adresa, port 443 sa nepíše; `null`, keď domácnosť vlastnú nemá |
| prístupový kľúč | `{verejny, adresa}`; `verejny` je SPKI v base64url: P-256 (ES256) alebo RSA 2048 až 4096 (RS256) |
| kľúč domu | `{verejny, adresa: null}`; `verejny` je SPKI v base64url: Ed25519 |
| označenie kľúča | SHA-256 zo SPKI, base64url |

**Číslo domácnosti** je začiatok odtlačku zakladacej listiny v base32. Domácnosť prevedená z portálu si nechá svoje náhodné. Kto domácnosť
zakladá a číslo osoby ešte nemá, dostane ho z odtlačku svojho prvého kľúča, pozvaný dostane náhodné. Číslo človeka je vo všetkých
domácnostiach rovnaké a nemení sa. Náhodné číslo domácnosti môže napísať hocikto, preto sa k nemu vždy pamätá aj celý odtlačok zakladacej
listiny.

**Listina** je záznam a pole `podpis`:
```json
{"domacnost": "d_…", "cislo": 7, "osoba": "o_…", "uloha": "dospely", "prava": {"kamery": false}, "miestnosti": null,
 "od": null, "do": null, "stav": "plati", "kto": "o_…", "kedy": "2027-03-01T08:00:00Z",
 "podpis": {"v": 1, "predosla": "<id predošlej>", "kluc": "<označenie>", "klient": "<base64url>", "overovac": "<base64url>",
            "sig": "<base64url>"}}
```
- `id` listiny je SHA-256 z `redimo-domov-listina/v1\n` + `canonical({"predosla", "v": 1, "zaznam"})`, kde `zaznam` je všetko okrem
  `podpis`. Tých istých 32 bajtov dostane zariadenie ako výzvu.
- **Kľúč domu** má `klient` aj `overovac` `null` a `sig` je podpis `redimo-domov-kluc-domu/v1\n` + výzva. Že ju človek potvrdil, sa z listiny
  overiť nedá, zaručuje to počítač domu. Iný dom podľa `adresa: null` vidí, že ide o kľúč domu.
- Pri prístupovom kľúči `klient` je `clientDataJSON`, `overovac` je `authenticatorData`. Sedieť musí druh `webauthn.get`, výzva, pôvod `https://` + `adresa`,
  odtlačok mena adresy (`rp.id`), potvrdená prítomnosť aj overenie človeka a podpis. Rám cudzej stránky sa neprijme.
- `prava` obsahuje len rozdiely od tabuľky: `true` pridáva, `false` odoberá. `miestnosti` `null` znamená všetky, pri dieťati žiadne.
  Platí od `od` vrátane do `do` bez neho. Správca má `{}` a tri `null`.
- `cislo` členstva rastie po jednom, vlastnú číselnú radu má `umiestnenie`.
- `stav` členstva je `plati`, `pozastavene` alebo `zrusene`. Pozastavené nesie celý záznam, aby sa dal vrátiť.
- Nová listina sa smie od hodín uzla líšiť najviac o 10 minút a nesmie byť staršia než predošlá.

Záznam členstva je presne spoločný tvar s portálom, preto nemá pole `druh`. Ostatné majú `druh`, `domacnost`, `kedy` a tieto polia:

| `druh` | Podpíše | Polia a význam |
|---|---|---|
| `zalozenie` | zakladateľ kľúčom, ktorý uvádza | `domacnost`: `null` alebo číslo z portálu; `cislo`: posledné číslo členstva z portálu, inak 0; `osoba`; `kluc`; `obnova`: verejný Ed25519 kľúč z kódu; `uzol`; `sol`; je to zároveň umiestnenie číslo 1 |
| `prijatie` | ten, kto prijíma | `osoba`; `ponuka`: id listiny, ktorou sa stal správcom alebo zakladateľom; `obnova`: pri zakladateľstve nový kľúč z kódu, inak `null` |
| `zakladatel` | zakladateľ | `osoba`: správca, ktorému zakladateľstvo ponúka |
| `novy_kod` | zakladateľ | `obnova` |
| `pozvanka` | správca | `osoba`: člen; `kod`: SHA-256 z `redimo-domov-pozvanka/v1\n` + kód z odkazu; `do`: najviac 7 dní |
| `kluc` | vlastný kľúč, alebo s kódom kľúč, ktorý pridáva; kľúč domu zapíše správca | `osoba`; `kluc`; `kod`: kód z pozvánky (tvar `sol`) alebo `null`, pri kľúči domu vždy `null` |
| `kluc_koniec` | ten istý človek alebo správca | `osoba`; `kluc`: označenie |
| `obnova` | kľúč z obnovovacieho kódu | `osoba`: správca; `kluc`; `obnova`: nový; `klient` a `overovac` sú `null` |
| `umiestnenie` | správca | `cislo`; `uzol`; `adresa` |
| `skupina` | správca | `skupina`: `nova` ju založí a jej číslo je z odtlačku tejto listiny; `s_…` je súhlas so vstupom; `null` odchod |
| `polozka` | správca, pri vlastnej prítomnosti dospelý | `polozka`; `zapnute`; `osoba`: `null`, alebo kto vypína svoju prítomnosť |

**Mimo reťaze domácnosti:**

| `druh` | Podpíše | Polia a význam |
|---|---|---|
| `dom_skupiny` | správca domu, ktorý je v skupine najdlhšie; o ňom samom správca ďalšieho | `skupina`; `domacnost`; `suhlas`: id listiny `skupina` pridávaného domu; `stav`; `kedy`. Reťaz skupiny začína zakladajúcou listinou `skupina` |
| `moj_dom` | človek vlastným kľúčom v dome `z` | `osoba`; `z`; `do`; `cislo`; `stav`; `kedy`; `predosla` je `null`. „Dom `do` je tiež môj.“ Platí vyššie číslo, pri rovnakom zrušenie |

- **Prístupový kľúč patrí k adrese.** Po zmene adresy smie starý kľúč ešte 30 dní pridať nový tomu istému človeku, nič iné. Kľúč domu od adresy
  nezávisí.
- **Kľúč domu** má človek najviac jeden a len kým nemá prístupový. Kto sa po zrušení vráti, dostane nový.
- **Meno, účet a telefóny** v listinách nie sú. Drží ich tabuľka `clenovia_ucty` v tomto dome a v jeho zašifrovanej zálohe.
- **Kľúč z pozvánky alebo z kódu** otvorí osobné veci až po siedmich dňoch, ak človek v domácnosti už nejaký kľúč mal. Pridaním
  ďalšieho sa to neobíde.
- **Uloženie** má len rozhranie `UlozisteListin`. Každá domácnosť má listiny oddelené, mimo tabuliek verejnej siete.
