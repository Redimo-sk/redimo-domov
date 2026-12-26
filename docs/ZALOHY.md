# Zálohy domácnosti

## Čo sa zálohuje
Každý deň o 03:30 sa celé zálohujú všetky tri stroje: `ha` (Home Assistant), `mozog` (databáza, profil, trezor)
a `agenti`. Domácnosť pritom beží ďalej. Ostáva 7 denných, 4 týždenné a 3 mesačné zálohy, staršie sa mažú samy.
Nezálohuje sa samotný Proxmox a súbor `/etc/redimo-domov/instalacia.json`. Ten si odložte.

## Kam
Na **iný disk, sieťový disk alebo USB disk**. Nikdy nie na disk, na ktorom stroje bežia. Sieťový disk nesmie byť
stroj na tom istom počítači, to kontrola nespozná.
1. V Proxmoxe otvorte Datacenter, Storage, Add. Sieťový disk je NFS alebo SMB/CIFS, pripojený disk je Directory.
   Pri obsahu (Content) zvoľte Backup, pri USB disku a inom priečinku nechajte agenta nastaviť `is_mountpoint`.
   Nový disk sa najprv formátuje, čím sa **všetko na ňom zmaže**.
2. Názov úložiska zapíše agent do `instalacia.json`. `cas` a `drz` sú nepovinné:
   `"zalohy": {"ulozisko": "zalohy", "cas": "03:30", "drz": {"denne": 7, "tyzdenne": 4, "mesacne": 3}}`
3. Potom spustí `bin/domov sprav 12-zalohy` a po prvej zálohe `bin/domov skus-obnovu`.

**Keď zatiaľ nemáte kam,** smiete zálohu výslovne odložiť: `bin/domov zalohy odlozit`. Inštalácia pokračuje ďalej, domácnosť sa
však nezálohuje. Keby sa pokazil disk alebo počítač, prídete o jej nastavenie, pamäť aj heslá v trezore. Pripomína to doklad o
odovzdaní aj nočná kontrola. Odloženie zruší `bin/domov zalohy pokracovat`, alebo miesto zálohy zapísané v `instalacia.json`.

Skúšku obnovy treba zopakovať aspoň raz za 90 dní. Obnoví `mozog` ako dočasný stroj bez siete, overí databázu a trezor
a stroj zmaže. Zálohy strojov `ha` a `agenti` táto skúška neoveruje.

## Keď počítač vypadne uprostred zálohy
Výpadok prúdu alebo reštart počas zálohy nechá stroj v Proxmoxe zamknutý (`backup`, `snapshot`, `snapshot-delete`). Proxmox ho
potom po štarte nezapne a nevezme ho ani ďalšia záloha. Dom si s tým poradí sám:
- Po štarte počítača jednotka `redimo-domov-zamky` stroj odomkne, zmaže dočasnú snímku `vzdump` a zapne ho. Raz za hodinu to
  skúša znova. Týka sa to len troch strojov domácnosti, a len keď na nich nič nebeží. Iných zámkov a snímok sa nedotkne.
- Správcovi to potom raz v noci povie jedna veta. Stroj, ktorý sa zdvihnúť nepodarilo, ukáže `bin/domov over` aj s radou.
- Reštart počítača na bežiacu zálohu počká, najviac 25 minút, a aktualizácia hodinu. Keď počítač vypínate, nečaká sa, môže už
  bežať z batérie.

Ručne to isté urobí `bin/domov zalohy zdvihni`. Počkať na zálohu pred reštartom sa dá príkazom `bin/domov zalohy pockaj`.
Záloha, ktorá sa prerušila, chýba. Ďalšia príde nasledujúcu noc.

Ak iný príkaz drží zámok, po štarte naň dom počká najviac 25 minút. Aj keď ho nezíska, pred reštartom počká na zálohu.
Nočná kontrola čaká na zámok najviac 55 minút. Ak ho nezíska, upozorní správcu, že kontrolu aj prípadnú zálohu do skupiny vynechala.

## Kto má zálohu, má aj heslá
V zálohe stroja `mozog` je trezor **aj jeho kľúč** `/etc/kardea-trezor/kluc`. Obnova je preto jednoduchá a heslá
fungujú hneď, bez obnovovacieho kódu trezora. Kto sa však k zálohe dostane, vie si z nej heslá domácnosti prečítať.
- Miesto so zálohami chráňte ako kľúč od domu: vlastné heslo, žiadny prístup pre hostí, USB disk pod zámkom.
- Keď sa disk so zálohami stratí, vymeňte heslá a kľúče účtov, ktoré sú v trezore.
- Obnovovací kód trezora potrebujete, ak ostane databáza bez kľúča. Bez kľúča aj bez kódu heslá neobnoví nikto, ani Redimo.

## Obnova po výmene disku
1. Disk so zálohami **odpojte** a nainštalujte Proxmox podľa [NAVOD-CLOVEK.md](NAVOD-CLOVEK.md), kroky 1 a 2.
2. Disk so zálohami pripojte a v Proxmoxe ho znova pridajte ako úložisko. **Neformátujte ho.** Voľba
   Disks, Directory, Create ho zmaže, tú nepoužite.
3. V úložisku otvorte Backups. Pre `redimo-domov-mozog`, `redimo-domov-agenti` a `redimo-domov-ha` vyberte
   poslednú zálohu, dajte Restore, nechajte pôvodné číslo a vyberte nový disk. Potom stroje spustite.
4. Až teraz pustite agenta. Na novom disku nemá prístup ani súbory, začne preto bodmi 2 až 5 z
   [NAVOD-AGENT.md](NAVOD-AGENT.md), časť Začiatok. Keď pripojenie skončí hlásením `REMOTE HOST IDENTIFICATION HAS CHANGED`,
   počítač má po novej inštalácii nový kľúč: na notebooku spustite `ssh-keygen -R ADRESA` a skúste to znova. Agent potom vráti
   `instalacia.json` a spustí `bin/domov sprav 01-stroje`, ktorý nájde obnovené stroje. Keby ho spustil skôr, vytvoril by nové
   prázdne.
5. V úložisku zapnite starým zálohám Change Protection, aby ich nová denná záloha časom nezmazala. Potom agent
   spustí `bin/domov sprav 12-zalohy`, `bin/domov skus-obnovu` a `bin/domov sprav 13-odovzdanie`, ktorý na novom disku znova zapne nočnú
   kontrolu a aktualizácie. Čo ešte chýba, povie `bin/domov over`.

Zmeny od poslednej zálohy sa nevrátia, najviac teda jeden deň.

## Záloha u domov domácej skupiny
Kto má viac domov v domácej skupine ([SIET.md](SIET.md)), má navyše zašifrovanú zálohu v dvoch iných domoch, pri dvojici v tom druhom. Je v nej databáza a profil
domácnosti. **Nie sú v nej heslá, prihlásenia ani Home Assistant,** denné zálohy na disk preto nenahrádza.
- Robí sa sama pri nočnej kontrole, ručne príkazom `bin/domov skupina zaloha`. Pred odoslaním sa skúšobne prečíta. Či ju domy majú, ukáže
  `bin/domov skupina stav`. Keď sa predošlá ešte prenáša, nová počká najviac tri dni.
- Šifruje sa kľúčom odvodeným od kľúča trezora. Domy, ktoré ju držia, ju neotvoria. Bez papierového **obnovovacieho kódu trezora**
  ju po strate počítača neotvorí nikto.

### Nový počítač z takej zálohy
Ide to aj bez centrály. Potrebujete papierový obnovovací kód trezora **starého** počítača a prístup do iného domu skupiny. Príkazy
spúšťa agent, kódy zadávate vy.
1. Na novom počítači prejdú kroky `00` až `04` ako pri novej inštalácii. Dostane vlastný trezor a **nový obnovovací kód trezora**,
   odložte si aj ten. Ďalej zatiaľ nepokračujte: na počítač, ktorý už má profil z kroku `06-domacnost`, sa obnova nepustí.
2. V konzole stroja `mozog` zadajte `domov-trezor vloz KARDEA_STARY_OBNOVOVACI_KOD` a dvakrát prepíšte kód **starého**
   počítača. Len ten zálohu otvorí. Po obnove sa z trezora sám odoberie.
3. `bin/domov siet stav` ukáže, čo do siete domácností odchádza a čo nikdy. Keď súhlasíte, agent spustí
   `bin/domov siet suhlasim`. Bez siete by sa nový počítač k zálohe nedostal.
4. V inom dome spustite `bin/domov skupina vydaj-zalohu <dom>`. Kód platí 10 minút a na jeden raz.
5. Na novom počítači spustite `bin/domov skupina obnov` a vložte celý text QR kódu, začína sa `REDIMO:`. Krátky kód nový
   počítač nepozná. Sieť sa zapne sama. Priebeh ukáže `bin/domov skupina stav`, sťahovanie po prerušení pokračuje. Keby
   trvalo viac než deň, vypýtajte si nový kód, začne sa tam, kde sa skončilo.
6. Keď je záloha celá, spustite `bin/domov skupina obnov dokonci`.
7. `bin/domov dalsi` pokračuje ako po obnove z disku: účty AI, nové adresy strojov v profile, moduly, zálohy. Heslá
   a prístupy zadajte znova. Home Assistant je na novom počítači prázdny, zariadenia doň treba pridať znova alebo obnoviť
   jeho vlastnú zálohu.
8. Pri kroku `06-domacnost` zadajte v konzole stroja `mozog` `domov-clenovia obnov` a prepíšte papierový **obnovovací kód
   domácnosti**, je to iný kód než kód trezora. Kľúče ľudí ostali v starom počítači a tento bez neho nič nepodpíše. Dostanete
   nový kód.
9. Po kroku `08-hlas` sa správca prihlási v aplikácii Home Assistant a potvrdí v telefóne, že domácnosť beží na novom počítači. Až potom ho
   ostatné domy uznajú. Musí to stihnúť do dňa od zadania kódu z bodu 5. Keď nie, zopakujte body 4 a 5, záloha sa už znova nesťahuje.

Keď počítač ukradli, dajte dom najprv odobrať zo skupiny, aby sa vymenil jej kľúč, a potom ho pridajte znova.

Celý postup je odskúšaný so skutočným programom na falošných strojoch, na skutočnom počítači ešte nie. Kým vydanie nemá údaje
centrály, sieť ani skupina nejdú, spoliehajte sa na denné zálohy na disk.

## Čo mať uložené mimo počítača
- obnovovací kód trezora, vytlačený; kód starého počítača vyhoďte, až keď je obnova hotová,
- obnovovací kód domácnosti, vytlačený,
- heslo správcu Proxmoxu,
- prihlásenie k miestu so zálohami, prípadne jeho šifrovací kľúč,
- kópiu súboru `/etc/redimo-domov/instalacia.json`,
- tento návod.
