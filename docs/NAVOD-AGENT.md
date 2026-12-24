# Návod na inštaláciu pre agenta

Stav: vývojová verzia. Kroky označené „pripravuje sa“ ešte nejdú spustiť a celá inštalácia na čistom počítači ešte neprebehla.
**Inštaluj len na skúšobný počítač.** Najprv nech ti človek jasne potvrdí, že na ňom nič nepotrebuje.

## Začiatok
1. Skopíruj celý repozitár na počítač s Proxmox VE do `/opt/redimo-domov`. Ak tam priečinok už je, neprepisuj ho
   a opýtaj sa človeka.
2. Všetky príkazy spúšťaj ako `root` z `/opt/redimo-domov`, napríklad `cd /opt/redimo-domov && bin/domov dalsi`.
   Opýtaj sa, či ide o nový dom, alebo o náhradu počítača, ktorý mal zálohu. Náhradu po kroku `04-ha` veď podľa kapitoly
   Nový počítač zo zálohy iného domu, zálohu na disku podľa [ZALOHY.md](ZALOHY.md).
3. Heslo na SSH zadáva človek do výzvy terminálu. Potom nastav prihlásenie kľúčom, aby ho nezadával znova. Kľúč si vytvor
   (`ssh-keygen -t ed25519`) a jeho verejnú časť prenes: na Linuxe a macOS `ssh-copy-id root@ADRESA`, vo Windows
   `type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh root@ADRESA "cat >> /root/.ssh/authorized_keys"`. Na konci ho človek odoberie.

## Pravidlá
- Všetko spúšťaj cez `bin/domov`.
- `bin/domov over <krok>` len číta. `bin/domov sprav <krok>` mení a dá sa zopakovať.
- Pridaj `--json`, keď chceš výsledok spracovať, a `--nasucho`, keď chceš vidieť príkazy bez vykonania.
- Návratový kód 0 = v poriadku, 1 = kontrola neprešla, 2 = chybné použitie, 3 = treba človeka.
- Tajomstvá zadáva človek v konzole stroja `mozog`. Ty mu povieš presný príkaz a počkáš, kým povie „hotovo“.

## Poradie krokov
| Krok | Čo urobí | Čo robí človek | Stav |
|---|---|---|---|
| `00-pripravenost` | overí procesor, pamäť, disk, virtualizáciu, sieť a čas | nič | hotový, čaká na skúšku na čistom počítači |
| `01-stroje` | stiahne a overí obrazy, vytvorí stroje `ha`, `mozog` a `agenti` | nič | hotový, čaká na skúšku na čistom počítači |
| `02-mozog` | systém, databáza, úložisko pre pamäť a brána modelov | nič | hotový, overený na čistom Debiane 13 |
| `03-trezor` | založí trezor domácnosti | v konzole stroja `mozog` si zobrazí a odloží obnovovací kód | hotový, overený na čistom Debiane 13 |
| `04-ha` | nastaví Home Assistant, doplnky Mosquitto a SSH a integráciu MQTT | vytvorí si účet správcu a vloží token | hotový, overený na čistom Home Assistant OS |
| `05-ucty` | pripojí účty AI k bráne modelov | vloží kľúč svojho účtu AI, ak chce rozhovor | hotový, overený na čistom Debiane 13 |
| `06-domacnost` | z Home Assistanta navrhne profil: ľudia, izby, zariadenia, moduly podľa [PROFIL.md](PROFIL.md) | odpovie na otázky a potvrdí návrh | hotový, overený na vymyslenej domácnosti |
| `07-kardea` | jadro Kardey a jej služby | nič | pripravuje sa |
| `08-hlas` | citlivé zariadenia dá mimo dosahu hlasu, bezpečné nové ponúka sám; slovenské povely bez internetu, miestny hlas a s účtom AI aj rozhovor | povie alebo napíše skúšobnú vetu, rozhodne o citlivých zariadeniach | strážca, potvrdzovanie, povely a rozhovor overené v Home Assistante 2026.12, povely a miestny hlas aj na čistom Home Assistant OS; čaká skutočný telefón |
| `09-moduly` | nasadí zapnuté moduly podľa [MODULY.md](MODULY.md), zatiaľ hlásenia, svetlá, budík, kúrenie, ráno a večer, odchod a dohľad, a poistku teploty | vyberie, čo chce: `bin/domov modul zapni` alebo `vypni` a id modulu | nasadenie a tieto moduly vyskúšané v Home Assistante 2026.12; ostatné sa pripravujú |
| `10-agenti` | pracovisko agentov domácnosti: zmenu pripravia, nasadí sa až po schválení človekom | prihlási svojho agenta, ak ho chce | pripravuje sa |
| `10-portal` | portál a jeho účty | nastaví si prihlásenie | pripravuje sa |
| `11-kanal` | ak je modul `kanal` zapnutý, pripraví kľúče v trezore a službu spojenia s Redimo ID; vypnutý kanál nič nepotrebuje ([KANAL.md](KANAL.md)) | rozhodne, či ho chce; pošle Redimu výstup `bin/domov kanal-registracia`, dá kód pre `bin/domov kanal-kod`, zapne kanál v portáli a sám schvaľuje správy cez `bin/domov kanal schval` | napísaný, čaká na kľúč Redima vo vydaní a na skúšku na čistom Debiane 13 |
| `12-zalohy` | denná záloha strojov na iný disk a skúška obnovy, pozri [ZALOHY.md](ZALOHY.md) | vyberie miesto zálohy, hneď spustí prvú (Proxmox, Datacenter, Backup, Run now) a potom ty `bin/domov skus-obnovu`; dovtedy kontrola neprejde | napísaný, čaká na skúšku na čistom počítači |
| `13-odovzdanie` | overí celok, zapne samočinné aktualizácie a nočnú kontrolu, pripraví doklad pre človeka | vyskúša tri veci, prečíta si doklad a odoberie vám prístup | napísaný, čaká na skúšku na čistom počítači |
| `14-siet` | sieť domácností ([SIET.md](SIET.md)): vlastný používateľ, sieťový kľúč v trezore, ochrana a služba; službu domácej skupiny zapne, len keď dom skupinu má | prečíta si, čo odchádza a čo nikdy, a súhlasí alebo odmietne | napísaný, spojenie domov overené na skutočnej knižnici; čaká na údaje centrály vo vydaní a na skúšku na čistom Debiane 13 |

## Keď `bin/domov dalsi` ukáže krok, ktorý človek nechce
Kanál (`11-kanal`), agenti (`10-agenti`) a sieť sú moduly. Opýtaj sa raz. Ak človek nechce, over, že je modul vypnutý
(`bin/domov modul vypni kanal`), a spusti kontrolu kroku. S vypnutým modulom prejde a `dalsi` pokračuje. Kanál v tejto verzii
nezapínaj, vydanie ešte nemá kľúč Redima.

## Sieť domácností v kroku 14
1. Ukáž človeku celý text z `bin/domov siet stav`: čo odchádza a čo nikdy. Nezhrň ho a nerozhoduj zaň.
2. Keď súhlasí, spusti `bin/domov siet suhlasim`. Keď nechce, `bin/domov modul vypni siet`. Ten istý príkaz ju vypne aj neskôr, hneď.
3. Kým vydanie nemá údaje centrály, krok to povie a nič nespustí. Súhlas platí aj pre neskoršie vydanie.
4. `bin/domov siet priame zapnut` a `bin/domov siet dobrovolnicke zapnut` prezradia ďalším ľuďom internetovú adresu domácnosti. Zapni ich, len
   keď o to človek sám požiada.

## Domáca skupina
Človek, ktorý má viac domov, ich môže spojiť. Dom, ktorý je sám, ju nepotrebuje a nič navyše v ňom nebeží,
`bin/domov skupina stav` to povie jednou vetou.
1. Skupina ide až so zapnutou sieťou domácností. Potrebuje aj aplikáciu Domov, v ktorej správca zmeny potvrdí telefónom.
2. V prvom dome `bin/domov skupina zaloz` a potom `bin/domov skupina pridaj`. V druhom `bin/domov skupina pridaj --kod`,
   kód platí desať minút. Nech človek na oboch stranách porovná kontrolné číslo a obe zmeny potvrdí.
3. Službu skupiny zapína a po odchode uprace program sám, nikdy ju nezapínaj ručne. Keď krok `14-siet` hlási, že skupina
   mlčí, nečíta Home Assistant alebo nemá čerstvú zálohu, spusti `bin/domov sprav 14-siet` a pozri `bin/domov skupina stav`.
4. Naučené vety a kalendár si domy zatiaľ nevymieňajú, zdroj v dome ešte nie je. Budík ide do iného domu, len keď je
   jasné, komu patrí: izba nesie meno človeka alebo v dome býva jediný.
   Doplnok v `/opt/kardea/doplnky/<meno>/`, ktorý má `modul.json` a `NAVOD.md`, uvidia ostatné domy medzi riešeniami. Nenasadí
   sa im sám.
5. Pred vypnutím siete človeku povedz: kým je vypnutá, ostatné domy hlásia, že tento mlčí, a ich údaje sa tu o 29 dní
   zmažú. Natrvalo dom odíde príkazom `bin/domov skupina odid`, kým sieť ešte beží.

## Nový počítač zo zálohy iného domu
Starý počítač zhorel alebo ho ukradli, ale dom bol v domácej skupine. Presný postup je v [ZALOHY.md](ZALOHY.md), časť
Nový počítač z takej zálohy.
1. Kroky `00` až `04` sprav ako pri novom dome. **Po kroku `04-ha` zastav**, hoci `bin/domov dalsi` ponúkne `05-ucty`.
2. Človek v konzole stroja `mozog` zadá `domov-trezor vloz KARDEA_STARY_OBNOVOVACI_KOD` a prepíše papierový kód starého počítača.
   Ten kód od neho nepýtaj a nečítaj ho.
3. Ukáž mu celý text z `bin/domov siet stav`. Keď súhlasí, spusti `bin/domov siet suhlasim`.
4. Spusti `bin/domov skupina obnov`. Kód z iného domu, celý text od `REDIMO:`, mu daj na vstup, nikdy nie do príkazu.
5. `bin/domov skupina stav` ukazuje, koľko je stiahnuté. Keď je záloha celá, `bin/domov skupina obnov dokonci`. Kód 3 je
   v poriadku: čaká sa na telefón správcu.
6. Pokračuj príkazom `bin/domov dalsi`. Krok `06-domacnost` navrhne nové adresy strojov, ostatné v profile nechaj, ako prišlo
   zo zálohy.

Ak sa niečo preruší, zopakuj ten istý príkaz. Počítač, na ktorom už domácnosť je, obnova neprepíše.

## Profil domácnosti v kroku 06
1. Najprv nech človek v Home Assistante pridá zariadenia a zaradí ich do oblastí. Z oblastí vzniknú miestnosti.
2. `bin/domov sprav 06-domacnost` pripraví návrh v `/etc/kardea/domacnost-navrh` na stroji `mozog`. Opakovaný beh
   návrh len doplní, úpravy v ňom ostanú.
3. `bin/domov over 06-domacnost` vypíše otázky pre človeka, najviac dvanásť. Polož ich po jednej a odpovede zapíš
   do súborov návrhu: ľudí, názov domácnosti a moduly do `domacnost.json`, miestnosti s mikrofónom a reproduktorom
   do `miestnosti.json`, dôležité zariadenia do `roly.json`. Adresy v `stroje.json` doplní krok sám. Vlastník
   domácnosti musí byť aspoň jeden.
4. Človeku ukáž návrh vlastnými slovami. Keď povie, že súhlasí, spusti ty `bin/domov prijmi-profil`. Príkaz návrh
   overí, doterajší profil odloží a nový zapíše do `/etc/kardea/domacnost`. Neplatný návrh neprijme a povie, čo
   v ňom opraviť.
5. Keď neskôr pribudne izba alebo zariadenie, `bin/domov navrh-profilu` pripraví nový návrh a pokračuje sa bodom 3.
   Samotný krok platný profil nemení.

## Odovzdanie v kroku 13
1. `bin/domov sprav 13-odovzdanie` zapne časovače a pripraví doklad `/etc/redimo-domov/odovzdanie.html`. Skopíruj ho
   človeku do jeho počítača, nech si ho prečíta a vytlačí. Ten istý text je vedľa ako `.md`. Kartička pre hostí je
   v `/etc/redimo-domov/karticka.html`.
2. `bin/domov skus-s-clovekom` navrhne tri veci. Prejdi ich s človekom po jednej. Zapíš, čo povedal on, nie čo si myslíš ty:
   `bin/domov skus-s-clovekom povel ano`, alebo `bin/domov skus-s-clovekom povel nie svetlo ostalo tmavé`. Keď sa vec
   nedá vyskúšať, vezmi náhradnú zo zoznamu. Krok je hotový, až keď tri veci fungovali.
3. Nedokončenú zálohu alebo kanál krok len pripomenie. Povedz o nich človeku.
4. Nakoniec človeku ukáž v doklade časť „Keď agent skončí, odoberte mu prístup“. Kľúče z počítača nemaž sám, robí to
   človek. `bin/domov over 13-odovzdanie` vypíše, ktoré cudzie kľúče v počítači ostali.
5. Keď sa neskôr zmenia moduly, zálohy alebo účty, spusti krok 13 znova, doklad sa obnoví.

`/opt/redimo-domov` po inštalácii nemaž. Spúšťajú sa odtiaľ aktualizácie aj nočná kontrola (`bin/domov over --samo`).

## Čo je kde
- Nastavenie inštalácie je nepovinné, v `/etc/redimo-domov/instalacia.json`. Bez neho sa veľkosť strojov vyberie
  podľa pamäte počítača a adresy pridelí router. `bin/domov over 01-stroje` vypíše adresu a MAC každého stroja;
  nech ich človek v routeri rezervuje skôr, než budeš pokračovať.
- Home Assistant sa otvára v prehliadači na `http://ADRESA`, bez čísla portu. Presnú adresu vypíše kontrola kroku 01.
- Čísla vytvorených strojov sú v `/var/lib/redimo-domov/stroje.json`, výsledky kontrol vedľa v `instalacia.json`.
- Tajomstvá a obnovovací kľúč zadáva a číta človek v konzole stroja `mozog` (Proxmox, stroj `redimo-domov-mozog`,
  Console). Máš síce na počítači plné práva, ale tajomstvá nečítaj. Ak sa ti niektoré predsa zobrazí, povedz to
  človeku, aby ho vymenil.

## Keď sa niečo pokazí
1. Prečítaj celé hlásenie kontroly vrátane rady.
2. Oprav príčinu a zopakuj ten istý krok.
3. Po dvoch neúspešných pokusoch zastav a napíš človeku, čo sa stalo, čo si skúsil a aké má možnosti.
4. Ak je zapnutý kanál, ponúkni človeku, že sa spýtaš podpory. Pošli len technický opis, ktorý schváli.
