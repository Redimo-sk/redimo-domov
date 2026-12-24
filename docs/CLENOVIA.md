# Ľudia a ich domácnosti

Verzia 1.0 z 24. 12. 2026. Hotové sú pravidlá a listiny (`jadro/siet/clenstvo.py`), stránky, uloženie a spojenie uzlov ešte nie.
Sieť domácností a výmenu v domácej skupine opisuje [SIET.md](SIET.md).

## O čo ide
Jeden človek môže spravovať viac domácností, v iných byť len členom a medzi nimi si prepínať. Každý vidí iba svoje. Nepotrebuje na to
účet u nikoho: jeho totožnosť je kľúč v jeho telefóne a práva mu dáva podpísaná listina, ktorú si domácnosť overí sama, aj bez
internetu.

| Slovo | Význam |
|---|---|
| domácnosť | ľudia, izby a zariadenia pod jedným stálym číslom `d_…`; nie je to počítač |
| uzol | počítač s Redimo Domov; môže na ňom byť viac domácností, ich údaje sú oddelené |
| listina | krátky záznam, ktorý človek potvrdil odtlačkom prsta alebo tvárou |
| reťaz | všetky listiny domácnosti od zakladacej, každá nadväzuje na predošlú |
| správca | úloha `vlastnik`; upravuje dom, opravuje a spravuje členov |
| zakladateľ | správca, ktorého nemôže nikto iný odobrať; vždy práve jeden |
| obnovovací kód | papierový kód domácnosti pre prípad, že sa správca nevie prihlásiť; obnovovací kód uzla zo [SIET.md](SIET.md) je iná vec |

## Čo sa preberá z Jami a čo je iné
[Jami](https://jami.net) je program na hovory bez servera. Preberáme z neho, že totožnosť je kľúč človeka a nie účet, že ďalšie zariadenie
pridá zariadenie, ktoré už človek má, a že spoločný priestor je reťaz podpísaných zmien, ktorú má každý.

| V Jami | Tu | Prečo |
|---|---|---|
| vlastná aplikácia drží kľúč v súbore | prístupový kľúč telefónu alebo počítača | nič sa neinštaluje a kľúč sa nedá skopírovať zo súboru |
| kto stratí všetky zariadenia aj zálohu, príde o totožnosť | nová pozvánka od správcu alebo obnovovací kód | v rodine sa telefóny strácajú |
| účastníci sú si skoro rovní | úlohy, miestnosti, čas a jednotlivé práva | dieťa, hosť a technik nemajú robiť to isté |
| súbežné zmeny sa spájajú na každom zariadení | poradie určuje uzol, kde domácnosť beží | o zámku má v jednej chvíli platiť jedna odpoveď |

Cena za to: s domácnosťou sa dá hovoriť, len keď jej uzol žije. Ostatné domácnosti tým nie sú dotknuté.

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

- Kde je „nie“, vie správca právo jednotlivo pridať, kde je „áno“, odobrať. „Nikdy“ sa pridať nedá.
- Členovi sa dajú určiť miestnosti a čas od do. Hosť a technik musia mať koniec. Dieťa bez určených miestností neovláda nič.
- Správca má vždy všetko a bez konca. Kto má mať menej, dostane inú úlohu. Dohodnuté členstvo správcu platí, až keď ho nový správca
  prijme, dovtedy má práva dospelého.
- Právo sa vyhodnotí pri každej požiadavke na uzle, kde domácnosť beží. Kópia reťaze inde nič nepovolí.
- **Osobné veci človeka** (kalendár, budík, čo o ňom dom vie, zoznam jeho domácností) vidí len on, správca nie. Nie je to medzi právami,
  lebo sa to nedá udeliť. Pred tým, kto má v rukách samotný počítač a jeho disk, ich však program neochráni.

## Päť príbehov
**Nový člen.** Jana pridá Petra ako dospelého a pošle mu odkaz. Peter ho otvorí, priloží prst a je doma. Odkaz platí raz a najviac sedem
dní. Keď má Peter prísť až o týždeň, telefón si pripraví vopred, ale dom ho pustí až od určeného dňa.

**Dieťa.** Jana pridá Emu s jej izbou. Ema si rozsvieti u seba a nastaví svoj budík. Zámok, kamery ani kúrenie jej telefón nedá, ani keby
ju Jana chcela výnimočne pustiť: na to treba inú úlohu.

**Stratený telefón.** Peter má aj tablet, stratený telefón preto odhlási sám a nový ním pridá. Keby tablet nemal, telefón odhlási Jana
a pošle mu nový odkaz. Dom ho pustí hneď, jeho osobné veci sa otvoria až po siedmich dňoch. Nikto sa zaňho tak nemôže potichu
vydávať, ani Jana. Keď o všetko príde Jana ako zakladateľka, použije obnovovací kód: staré zariadenia skončia a dostane nový kód.

**Domácnosť sa osamostatní.** Chata beží na počítači v byte. Rodina kúpi počítač aj na chatu, údaje sa prenesú a Jana potvrdí jednu
listinu. Byt od tej chvíle na otázky o chate neodpovedá. Chata mala od začiatku vlastnú internetovú adresu, ktorá sa len presmeruje na nový
počítač, preto členovia nerobia nič. Keby sa adresa zmenila, každý člen do 30 dní raz potvrdí na starej adrese, že je to on, lebo
prístupový kľúč patrí k adrese. Kto to nestihne, dostane novú pozvánku.

**Odovzdanie správy.** Firme pomáhal začať Adam, je jej zakladateľom. Pridá Beátu ako správkyňu a ona to prijme. Potom jej ponúkne
zakladateľstvo. Beáta ho prijme a jej telefón pritom vytvorí nový obnovovací kód, starý prestane platiť. Adam potom odíde alebo ostane
napríklad ako technik do konca mesiaca. Kým Beáta neprijme, nemení sa nič a firma nikdy neostane bez správcu.

## Pravidlá
1. **Posledný správca sa nedá zrušiť** a zakladateľa nemôže nikto odobrať, znížiť mu úlohu, odhlásiť mu zariadenie ani mu poslať
   pozvánku. Zakladateľstvo odovzdá len on inému správcovi a ten ho musí prijať.
2. **Obnovovací kód má domácnosť od založenia.** Vráti prístup len správcovi, platí raz a hneď sa vymení. Mení ho zakladateľ. Keď odíde iný
   správca, program ho vyzve kód vymeniť, lebo ho odchádzajúci mohol poznať. Zakladateľstvo sa bez nového kódu neodovzdá.
3. **Zrušenie platí hneď,** aj keď hodiny meškajú. So zrušením končia aj kľúče a pozvánky človeka; po návrate dostane novú pozvánku.
4. **Súbeh dvoch správcov:** čo uzol prijme prvé, to platí, a druhý potvrdí svoju zmenu znova. Výnimkou je zrušenie, ktoré vyhráva
   v každom poradí: súbežné udelenie s rovnakým číslom vytlačí a program ho ponúkne správcovi znova. Vytlačiť udelenie nesmie ten, kto
   ním o správu prišiel. Z dvoch súbežných zrušení platí prvé.
5. **Listina sa overí sama:** treba k nej len reťaz domácnosti. Zmenená, vynechaná, cudzia alebo stará neprejde.
6. **Sťahovanie:** platí umiestnenie s najvyšším číslom. Uzol, ktorý bol vtedy vypnutý, to zistí, až keď listinu dostane, preto si po každom
   spustení najprv vypýta novšiu reťaz od domov skupiny a od telefónov členov, a až potom odpovedá.
7. **Keď starý uzol už nežije,** listina sa potvrdí na novom z kópie reťaze. S rovnakou adresou stačí telefón správcu, s novou treba
   najprv obnovovací kód, lebo starý kľúč na novej adrese nefunguje.
8. **Účet Redimo ID** je pohodlie, nikdy podmienka. Domácnosť žiadnu adresu ani kľúč nedostáva od dodávateľa.
9. Listiny nikdy nejdú do verejného denníka siete. Mená v nich nie sú, len čísla; meno k číslu pozná iba domácnosť.

## Prepínanie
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
| `adresa` | meno malými písmenami, prípadne `:port`; nie číselná adresa, port 443 sa nepíše |
| kľúč zariadenia | `{verejny, adresa}`; `verejny` je SPKI v base64url: P-256 (ES256) alebo RSA 2048 až 4096 (RS256) |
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
- `klient` je `clientDataJSON`, `overovac` je `authenticatorData`. Sedieť musí druh `webauthn.get`, výzva, pôvod `https://` + `adresa`,
  odtlačok mena adresy (`rp.id`), potvrdená prítomnosť aj overenie človeka a podpis. Rám cudzej stránky sa neprijme.
- `prava` obsahuje len rozdiely od tabuľky: `true` pridáva, `false` odoberá. `miestnosti` `null` znamená všetky, pri dieťati žiadne.
  Platí od `od` vrátane do `do` bez neho. Správca má `{}` a tri `null`.
- `cislo` členstva rastie po jednom, vlastnú číselnú radu má `umiestnenie`.
- Nová listina sa smie od hodín uzla líšiť najviac o 10 minút a nesmie byť staršia než predošlá.

Záznam členstva je presne spoločný tvar s portálom, preto nemá pole `druh`. Ostatné majú `druh`, `domacnost`, `kedy` a tieto polia:

| `druh` | Podpíše | Polia a význam |
|---|---|---|
| `zalozenie` | zakladateľ kľúčom, ktorý uvádza | `domacnost`: `null` alebo číslo z portálu; `cislo`: posledné číslo členstva z portálu, inak 0; `osoba`; `kluc`; `obnova`: verejný Ed25519 kľúč z kódu; `uzol`; `sol`; je to zároveň umiestnenie číslo 1 |
| `prijatie` | ten, kto prijíma | `osoba`; `ponuka`: id listiny, ktorou sa stal správcom alebo zakladateľom; `obnova`: pri zakladateľstve nový kľúč z kódu, inak `null` |
| `zakladatel` | zakladateľ | `osoba`: správca, ktorému zakladateľstvo ponúka |
| `novy_kod` | zakladateľ | `obnova` |
| `pozvanka` | správca | `osoba`: člen; `kod`: SHA-256 z `redimo-domov-pozvanka/v1\n` + kód z odkazu; `do`: najviac 7 dní |
| `kluc` | vlastný kľúč, alebo s kódom kľúč, ktorý pridáva | `osoba`; `kluc`; `kod`: kód z pozvánky (tvar `sol`) alebo `null` |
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

- **Kľúč patrí k adrese.** Po zmene adresy smie starý kľúč ešte 30 dní pridať nový tomu istému človeku, nič iné.
- **Kľúč z pozvánky alebo z kódu** otvorí osobné veci až po siedmich dňoch, ak človek v domácnosti už nejaký kľúč mal. Pridaním
  ďalšieho sa to neobíde.
- **Uloženie** má len rozhranie `UlozisteListin`. Každá domácnosť má listiny oddelené, mimo tabuliek verejnej siete.
