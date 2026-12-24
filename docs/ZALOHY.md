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

Skúšku obnovy treba zopakovať aspoň raz za 90 dní. Obnoví `mozog` ako dočasný stroj bez siete, overí databázu a trezor
a stroj zmaže. Zálohy strojov `ha` a `agenti` táto skúška neoveruje.

## Kto má zálohu, má aj heslá
V zálohe stroja `mozog` je trezor **aj jeho kľúč** `/etc/kardea-trezor/kluc`. Obnova je preto jednoduchá a heslá
fungujú hneď, bez obnovovacieho kódu. Kto sa však k zálohe dostane, vie si z nej heslá domácnosti prečítať.
- Miesto so zálohami chráňte ako kľúč od domu: vlastné heslo, žiadny prístup pre hostí, USB disk pod zámkom.
- Keď sa disk so zálohami stratí, vymeňte heslá a kľúče účtov, ktoré sú v trezore.
- Obnovovací kód potrebujete, ak ostane databáza bez kľúča. Bez kľúča aj bez kódu heslá neobnoví nikto, ani Redimo.

## Obnova po výmene disku
1. Disk so zálohami **odpojte** a nainštalujte Proxmox podľa [NAVOD-CLOVEK.md](NAVOD-CLOVEK.md), kroky 1 a 2.
2. Disk so zálohami pripojte a v Proxmoxe ho znova pridajte ako úložisko. **Neformátujte ho.** Voľba
   Disks, Directory, Create ho zmaže, tú nepoužite.
3. V úložisku otvorte Backups. Pre `redimo-domov-mozog`, `redimo-domov-agenti` a `redimo-domov-ha` vyberte
   poslednú zálohu, dajte Restore, nechajte pôvodné číslo a vyberte nový disk. Potom stroje spustite.
4. Až teraz pustite agenta. Vráti `instalacia.json` a spustí `bin/domov sprav 01-stroje`, ktorý nájde obnovené stroje.
   Keby ho spustil skôr, vytvoril by nové prázdne.
5. V úložisku zapnite starým zálohám Change Protection, aby ich nová denná záloha časom nezmazala. Potom agent
   spustí `bin/domov sprav 12-zalohy` a `bin/domov over`.

Zmeny od poslednej zálohy sa nevrátia, najviac teda jeden deň.

## Záloha u domov domácej skupiny
Kto má viac domov v domácej skupine ([SIET.md](SIET.md)), má navyše zašifrovanú zálohu v dvoch z nich. Je v nej databáza a profil
domácnosti. **Nie sú v nej heslá, prihlásenia ani Home Assistant,** denné zálohy na disk preto nenahrádza.
- Robí sa sama pri nočnej kontrole, ručne príkazom `bin/domov skupina zaloha`. Pred odoslaním sa skúšobne prečíta. Či ju domy majú, ukáže
  `bin/domov skupina stav`. Keď sa predošlá ešte prenáša, nová počká najviac tri dni.
- Šifruje sa kľúčom odvodeným od kľúča trezora. Domy, ktoré ju držia, ju neotvoria. Bez papierového **obnovovacieho kódu** ju po strate
  počítača neotvorí nikto.

### Nový počítač z takej zálohy
Ide to aj bez centrály. Potrebujete papierový obnovovací kód **starého** počítača a prístup do iného domu skupiny. Príkazy
spúšťa agent, kódy zadávate vy.
1. Na novom počítači prejdú kroky `00` až `04` ako pri novej inštalácii. Dostane vlastný trezor a **nový obnovovací kód**,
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
7. Správca do dňa od zadania kódu potvrdí v telefóne, že domácnosť beží na novom počítači. Až potom ho ostatné domy
   uznajú. Keď to nestihne, zopakujte body 4 a 5, záloha sa už znova nesťahuje.
8. `bin/domov dalsi` pokračuje ako po obnove z disku: účty AI, nové adresy strojov v profile, moduly, zálohy. Heslá
   a prístupy zadajte znova. Home Assistant je na novom počítači prázdny, zariadenia doň treba pridať znova alebo obnoviť
   jeho vlastnú zálohu.

Keď počítač ukradli, dajte dom najprv odobrať zo skupiny, aby sa vymenil jej kľúč, a potom ho pridajte znova.

Celý postup je odskúšaný so skutočným programom na falošných strojoch, na skutočnom počítači ešte nie. Kým vydanie nemá údaje
centrály, sieť ani skupina nejdú, spoliehajte sa na denné zálohy na disk.

## Čo mať uložené mimo počítača
- obnovovací kód trezora, vytlačený; kód starého počítača vyhoďte, až keď je obnova hotová,
- heslo správcu Proxmoxu,
- prihlásenie k miestu so zálohami, prípadne jeho šifrovací kľúč,
- kópiu súboru `/etc/redimo-domov/instalacia.json`,
- tento návod.
