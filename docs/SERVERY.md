# Serverová sústava jedného samostatného uzla

Tento návod je pre správcu a inštalačného agenta. Jeden uzol je jedna samostatne spravovaná domácnosť alebo prevádzka. Jeden fyzický počítač v základnej zostave poskytuje tri oddelené servery. Externé služby sa pripájajú osobitne. [Súpis rolí](../instalacia/servery/roly.json) uvádza presné názvy, druh, poradie štartu a dodané jednotky. Súpis slúži na orientáciu. Do inštalátora vstupuje len jedna z dvoch zostáv nižšie alebo jeho automatická voľba.

**Pri novom dome začnite overením počítača a jeho vlastníka. Inštalácia Proxmoxu môže vymazať celý disk.** Počítač s cudzími službami, existujúcim domom, nejasným vlastníkom alebo potrebnými údajmi nepoužite bez samostatného plánu. Inštalátor v tejto verzii nenasadí tri servery každý na inom fyzickom hostiteľovi.

```mermaid
flowchart TB
  subgraph dom["Samostatný uzol"]
    H["Hostiteľ Proxmox VE"]
    A["ha · Home Assistant OS"]
    M["mozog · Debian 13"]
    G["agenti · Debian 13"]
    H -->|správa| A
    H -->|správa| M
    H -->|správa| G
    A <-->|povely a stavy| M
    G -->|obmedzená odovzdávka| M
  end
  D["Zariadenia uzla"] <--> A
  T["Telefón alebo tablet"] -->|miestne HTTPS| M
  H -->|záloha troch strojov| Z["Oddelené úložisko"]
  M -.->|po súhlase| S["Centrála siete a relé"]
  M -.->|po povolení| P["Podpora a poskytovatelia"]
  H -.->|podľa voľby správcu| V["Podpísané vydania"]
```

Šípky vyjadrujú funkcie. Samy neudeľujú sieťové oprávnenia. Uzol si vytvorí vlastné členstvo, trezor aj profil. Neprenášajte kópiu prevádzkových údajov, účty ani identitu iného domu.

## 1. Výber zostavy

Poradie hodnôt v tabuľke je počet virtuálnych jadier, pamäť v MiB a veľkosť disku v GiB. Ide o limity pridelené strojom. Pri dimenzovaní hostiteľa počítajte aj s jeho vlastnou spotrebou.

| Rola a názov | Druh | [Najmenšia](../instalacia/servery/najmensia.json) | [Odporúčaná](../instalacia/servery/odporucana.json) | Štart po zapnutí hostiteľa |
|---|---|---|---|---|
| `ha` · `redimo-domov-ha` | VM, Home Assistant OS | 2 / 4096 / 32 | 4 / 6144 / 64 | druhé poradie, odstup 60 s |
| `mozog` · `redimo-domov-mozog` | neprivilegovaný LXC, Debian 13 | 4 / 5120 / 40 | 4 / 8192 / 100 | prvé poradie, odstup 20 s |
| `agenti` · `redimo-domov-agenti` | neprivilegovaný LXC, Debian 13 | 4 / 4096 / 40 | 4 / 8192 / 100 | prvé poradie, odstup 20 s |
| Spolu za disky hostí | jedno spoločné úložisko | 112 GiB | 264 GiB | bez rezervy na obnovu |

- [Požiadavky](POZIADAVKY.md) odporúčajú aspoň 4 jadrá s virtualizáciou, 16 GB pamäte, SSD 256 GB a kábel. Pre odporúčanú zostavu vyberte 6 alebo viac jadier, 32 GB a SSD 1 TB. [Krok 00](../rd/kroky/k00_pripravenost.py) vyžaduje Proxmox VE aspoň 8, virtualizáciu, aspoň 4 vlákna a hodnotu MemTotal aspoň 15 000 000 KiB. Samotné splnenie spodnej hranice nezaručuje rezervu na súbežné úlohy.
- [Krok 01](../rd/kroky/k01_stroje.py) pridelí voľné čísla cez Proxmox. Identifikuje stroje podľa presného názvu, druhu a značky `redimo-domov`. Názvy kontroluje v celom klastri. Pri zhode s iným domom nepridávajte jeho strojom značku a nepokračujte ako pri obnove. Súbor `/var/lib/redimo-domov/stroje.json` vytvára krok 01. Vzorové čísla ani súbor iného uzla nepoužite.
- VM používa q35, OVMF, procesor hostiteľa, pevnú pamäť, VirtIO, disk SCSI a hosťovského agenta. Obraz určuje [zoznam s odtlačkami](../instalacia/stiahnutia.json). Kontajnery používajú `unprivileged=1`, `nesting=1`, swap 1024 MiB a časové pásmo hostiteľa. Všetky tri majú `onboot=1`. Časový odstup nie je dôkazom pripravenosti aplikácie.
- Pri prvom vytvorení je poradie `ha`, `mozog`, `agenti`. Pri štarte už vytvorených strojov platí poradie v tabuľke. Inštalátor môže upraviť limity existujúceho stroja tejto domácnosti a zväčšiť disk. Disk nezmenšuje.

## 2. Čo nastaviť na mieste

Bez súboru `/etc/redimo-domov/instalacia.json` platí automatická voľba. [Načítanie nastavení](../rd/kontext.py) volí odporúčanú zostavu od 30 GiB pamäte a pri dostupnom mieste pre jej disky. Pri menšej kapacite môže prejsť na najmenšiu. Pri výslovnej voľbe v priloženom JSON už správca veľkosť určil. Príklady porovnajte s miestom inštalácie a s existujúcim nastavením. Neprepisujte hotový súbor celým príkladom.

| Pole | Predvoľba a miestne rozhodnutie |
|---|---|
| `zostava`, `stroje` | Zvoľte jeden príklad alebo automatiku bez pevných rozmerov. Vlastné hodnoty `jadra`, `pamat`, `disk` sú kladné celé čísla. |
| `ulozisko` | Pri `null` sa vyberá aktívne úložisko spoločné pre `images` aj `rootdir`. Voľné miesto na rôznych úložiskách sa nesčítava. |
| `most` | Predvolený most `vmbr0` musí viesť do siete nového uzla. Overte aj správnu sieť a oddelenie správy hostiteľa. |
| `siet` | Predvolené DHCP. V režime `pevna` určte lokálne `brana`, `dns`, `maska` a jedinečné `adresy` pre všetky tri roly. Kontajnery ich dostanú pri vytvorení. Adresu VM nastaví správca aj v Home Assistante, krok ju porovná. |
| `zalohy` | Pri `null` čaká výber cieľa na správcu. Po určení iného disku treba `ulozisko`. Ak ho správca nezmení, čas je 03:30 a uchováva sa 7 denných, 4 týždenné a 3 mesačné zálohy. Zvoľte bezpečný čas bez kolízií. |

Do vzorov nikdy nevpisujte hodnoty konkrétneho uzla. Miestny profil `/etc/kardea/domacnost/` a mapa pripojených strojov sú samostatné. Zmenu sieťovej adresy alebo mosta bežiaceho stroja plánujte osobitne. Zmena súboru sama nepotvrdzuje zmenu na stroji.

## 3. Závislosti, služby a spojenia

Pri inštalácii používajte [návod pre agenta](NAVOD-AGENT.md) a `bin/domov dalsi`. Kroky sa riadia závislosťami. Krok 13 príde na konci aj po vyššie číslovaných krokoch.

| Kroky | Kde a čo vzniká | Čo skontrolovať pred pokračovaním |
|---|---|---|
| 00, 01 | Hostiteľ a tri stroje | Vlastníctvo, kapacita, sieťový most, jedinečná mapa strojov, dostupnosť každého hosťa. Pre HA sa kontroluje HTTP na porte 80 a cesta `/manifest.json`. |
| 02, 03 | Mozog, [balíky](../instalacia/baliky.json), MariaDB, Qdrant a trezor | MariaDB 3306 a Qdrant 6333/6334 majú zostať miestne. Trezor vytvára vlastné hodnoty iba na tomto stroji. |
| 04 | Mozog pripraví Home Assistant, Mosquitto, SSH a integráciu MQTT | Správca overí vlastnú domácnosť. Pri cloudových zariadeniach musí mať príslušný účet prístup výlučne k tomuto domu. |
| 05, 06 | Miestna brána modelov a potvrdenie profilu | Bez účtu AI sa platené volania nepripravujú. Žiadne cudzie účty. Brána 4000 je miestna alebo chránená výlučne pre HA. |
| 07, 08 | Pamäť a hlas na mozgu v spolupráci s HA | Pamäť 4010 je miestna alebo dostupná najviac z HA. Overte rozsah povelov, ochranu citlivých zariadení, súhlas a pokoj pred každou používateľskou skúškou. |
| 09, 10 | Moduly na HA a voliteľné pracovisko v kontajneri agentov | Samotná existencia kontajnera nespúšťa AI. Odovzdávka prijíma podklady, návrh a stav. Agent nezíska trezor. Zmeny povoľuje človek. |
| 11, 12 | Voliteľný [kanál](KANAL.md) na mozgu a [zálohy](ZALOHY.md) hostiteľa | Kanál potrebuje vlastný kód. Zálohy troch strojov musia mať oddelený cieľ a doloženú obnoviteľnosť. |
| 14 | Mozog, ochrana siete, podpisovanie, preukaz a výmena | [Samostatný uzol](SAMOSTATNY-UZOL.md) ostáva mimo domácej skupiny. Pred súhlasom nič nezapínajte. Samotné dokončenie kroku nepotvrdí registráciu. |
| 15 | Miestny server aplikácie na mozgu s vlastnou certifikačnou autoritou | HTTPS v miestnej sieti, zariadenia pozýva správca. Overte osobitne prítomnosť klienta, dôveryhodnosť certifikátu, prihlásenie a verziu aplikácie. |
| 16, 17 | Miestny Git domu a rozhranie [pripojených služieb](SLUZBY.md) | Zrkadlo a ďalšie servery sa nepripájajú automaticky. Každú službu posúďte a potvrďte samostatne. |
| 13 | Odovzdanie, aktualizácie a nočná kontrola | Zapíšte verziu, zvolené aktualizácie, výsledky, otvorené položky a odobratie dočasného prístupu. Krok môže prejsť aj s odloženou zálohou alebo bez siete. |

Pri oddelenom nasadení centrály a relé platí samostatný návrh správcu siete. Vstup na relé sa nesmeruje na domácu VM, kontajnery ani správu Proxmoxu. Verejná predloha relé používa TCP 443 na prenos a TCP 80 len pre `/generate_204`. Zisťovanie verejnej adresy cez UDP 7842 je predvolene vypnuté. Požiadavka na ďalší port vyžaduje presne určený účel a rozhodnutie správcu siete. Centrála, podpora a relé nie sú súčasťou balíka pre domácnosť. Ich pravidlá sú vo verejnom repozitári v dokumentoch CENTRALA.md a PODPORA.md.

## 4. Čo preukazuje nepretržitú prácu

[Jednotky hostiteľa](../instalacia/hostitel/systemd/) a [jednotky mozgu](../instalacia/mozog/systemd/) sú predlohy. Skutočné spúšťanie závisí od povolených modulov, údržby a volieb správcu. Nepridávajte súbežné plánovače.

| Predloha | Plán | Potrebný miestny výsledok |
|---|---|---|
| Strážca hlasu | každých 5 minút | [Výsledok poslednej kontroly a séria za deň](../jadro/moduly/samokontrola/NAVOD.md). Odloženie a porucha sú samostatné stavy. |
| Ponuka zariadení | každé 4 minúty | Posledná zistená zmena a povolený rozsah. Nová ponuka neudeľuje súhlas s ovládaním. |
| Sieť | bežné kolo po 10 minútach, pri nedostupnosti skôr | Platný preukaz, posledná úspešná výmena, čakajúce požiadavky. Obnova relé nespúšťa druhú registráciu. |
| Git, certifikát aplikácie a adresy siete | po štarte, potom každých 15 minút | Stav konkrétnej služby. Git bez pripojeného zrkadla nemá čo synchronizovať. |
| Aktualizácie a skúšobňa | aktualizácie hodinovo podľa voľby, skúšobňa každú polhodinu po zapnutí | Skutočne prijatá verzia alebo dôvod odloženia. Skúšobňa ostáva bez povolenia vypnutá. |
| Kontrola hostiteľa, zálohy | kontrola o 01:20, čas zálohy podľa nastavenia | Záznam dokončenia, platný archív, výsledok izolovanej obnovy. Časy spustenia môžu mať rozptyl. |

Keď sa práca odkladá pre údržbu alebo nedostupného poskytovateľa, vyžadujte dôvod, čas ďalšieho povoleného pokusu a stav pôvodnej úlohy. Pri nejasnom výsledku najskôr overte pôvodný záznam. Spustenie časovača ani nulový návratový kód nenahrádzajú výsledok.

## 5. Rozšírená prevádzka a jej hranice

Nasledujúcich sedem rolí definuje požiadavky na rozšírenú prevádzku. Neurčujú počet fyzických serverov. Základná inštalácia ich všetky neposkytuje. Nezakladajte ďalšie stroje len podľa názvov v tejto tabuľke.

| Rola | Čo poskytuje základ | Čo treba doložiť osobitne |
|---|---|---|
| Portál a mobilná distribúcia | miestny server, výdaj a súčty čerstvých hlásení verzie Androidu | zhodu verejného portálu s vydaním, inštaláciu a použitie na každej platforme |
| Kapacita modelov | limit nákladov a výsledok rozhovoru oddelene od miestneho hlasu | aktuálnu kapacitu na ďalšiu prácu pre každého poskytovateľa |
| Správa práce | Git domu, želania, návrhy a poslednú poruchu každej stráženej služby | odovzdanie pôvodného prípadu riešiteľovi, revíziu a nezávislé posúdenie |
| Výsledok povelu | odpoveď služby na posledný povel a rozhovor v aplikácii | potvrdenie účinku na zariadení a odovzdanie nevyriešenej poruchy |
| Vydanie a návrat | overenie podpísaného vydania a miestna aktualizácia | oddelený zostavovateľ a posudzovateľ, izolované overenie, serverová brána, návrat presnej verzie |
| Plán a úschova | miestne zámky operácií | samostatné vydanie a odvolanie plánu, jednorazová spotreba aj po obnove, nezávislá úschova dokladov |
| Odolnosť | záloha a izolovaná skúška stroja mozog | nezávislá šifrovaná kópia a doklad obnovy všetkých potrebných rolí vrátane HA a agentov |

### Čo vidí správca pri odovzdaní

1. Na hostiteľovi použite existujúcu kontrolu `bin/domov over 15-aplikacia`. Skontrolujte čas oboch strojov.
   Aplikácia odovzdáva súčty hlásení Androidu spolu s pôvodným stavom servera. Počet pri rovnakej verzii
   zahŕňa ostré hlásenia staré najviac desať minút. Prehliadač ani skúšobná zostava počet nezvyšujú.
2. Rozlišujte výber prvého zariadenia, začiatok výdaja a osvedčenie verzie. Aplikácia sa musí ozývať
   z rovnakého zariadenia rovnakou verziou aspoň desať minút. Väčšia medzera než desať minút alebo
   posun času späť začne meranie znova. Po začiatku výdaja prvému zariadeniu sa čaká na jeho hlásenia.
   Pri chýbajúcom hlásení overte priamo na danom zariadení, či sa aplikácia otvorí a aké číslo uvádza.
3. Server si desať minút pamätá výsledok poslednej dokončenej požiadavky každého druhu. Prázdna
   odpoveď rozhovoru je neúspech. Pri neznámom výsledku povelu najprv skontrolujte stav zariadenia.
   Odpoveď služby sama osebe nedokazuje fyzický účinok. Prehľad neobsahuje otázky, odpovede ani ciele povelov.
4. Na mozgu čítajte [uložený výsledok strážcu](../jadro/moduly/samokontrola/NAVOD.md).
   Porovnajte stav miestnych kontrol, poslednú odpoveď poskytovateľa, rozpočet a trvajúce poruchy.
   Pri potrebe zásahu použite číslo pôvodnej poruchy v rámci daného uzla. Číslo neprenášajte medzi uzlami.

Krok 10 pripraví pracovisko agenta. Nástroj spúšťa človek. Základ neposkytuje automatické
prideľovanie opráv externým agentom ani nezávislé schválenie ich zmien. Činnosť časovačov
a dostupnosť pracoviska preto evidujte oddelene.

## 6. Výpadok a odovzdanie

1. Pri výpadku najprv odlíšte hostiteľa, HA, mozog, agentov a externé služby. Presvedčte sa, že nebeží obnova, aktualizácia ani záloha. Nepoužívajte plošný reštart alebo ručné odomykanie ako prvý krok.
2. Pri plánovanej obnove použite [pôvodný postup obnovy](ZALOHY.md). Na skúšku vyberte samostatný cieľ bez siete. Krok 12 preveruje databázu a trezor na oddelenej kópii mozgu. Pred aktiváciou zabráňte súčasnému behu dvoch kópií tej istej identity.
3. Po obnove znovu skontrolujte mapu strojov, čas, ochranu, profil, preukaz, skutočnú výmenu a verziu každej aplikácie. Nedávajte cudziemu domu prístup k obnovenému uzlu. Pri chýbajúcom doklade nechajte dotknutú funkciu označenú ako neoverenú.
4. Odovzdajte správcovi dátum, verziu, roly, rozsah funkcií a výsledky. Adresy, prístupové údaje a zálohy zostávajú v správe vlastníka uzla. Na verejné hlásenie stačí verzia, rola, čas a anonymný výsledok.
