# Návod pre vás

**Vývojová verzia, zatiaľ ju neinštalujte.** Návod si len prečítajte, krok 4 a odovzdanie ešte dokončujeme. Keď bude verzia pripravená,
napíšeme to v [README.md](../README.md).

Väčšinu práce urobí váš agent. Vy pripravíte počítač, prihlásite svoje účty a poviete, ako u vás doma žijete.

## 1. Pripravte počítač
- Vyberte počítač podľa [POZIADAVKY.md](POZIADAVKY.md) a pripojte ho káblom k routeru.
- **Všetko, čo je na jeho disku, sa zmaže.** Čo potrebujete, si najprv odložte inam. Disky, ktoré nechcete zmazať,
  z počítača radšej odpojte.
- Hneď po zapnutí počítača otvorte jeho nastavenie, zvyčajne klávesom Delete, F2, F10 alebo Esc. Nájdite voľbu
  Intel VT-x, AMD-V alebo SVM, zapnite ju (Enabled) a zmenu uložte. Bez nej virtuálne stroje nepobežia.

## 2. Nainštalujte Proxmox VE
Proxmox VE je bezplatný systém, v ktorom pobežia tri virtuálne stroje vašej domácnosti.
1. Na inom počítači si z proxmox.com stiahnite Proxmox VE 9, súbor s koncovkou `.iso`. V programe balenaEtcher
   vyberte tento súbor a USB kľúč a spustite zápis. Obyčajné skopírovanie súboru nestačí.
2. Zapnite z USB kľúča pripravený počítač a zvoľte inštaláciu.
3. Vyberte disk, krajinu a časové pásmo. Pri disku skontrolujte veľkosť a názov, celý sa prepíše. Zadajte heslo
   správcu a svoj e-mail. Heslo si uložte.
4. Pri sieti zadajte názov `redimo-domov.home.arpa` a nechajte ponúknutú adresu. Zapíšte si ju a v routeri ju
   počítaču rezervujte, aby ju nedostalo iné zariadenie.
5. Po reštarte vyberte USB kľúč. Na inom počítači v prehliadači otvorte `https://ADRESA:8006`, napríklad
   `https://192.0.2.50:8006`, len s číslami, ktoré ste si zapísali. Prehliadač upozorní na certifikát. Je to
   v poriadku, lebo ho počítač vydal sám sebe. Prihláste sa menom `root`, to je účet správcu.

## 3. Pripravte si účty
Pozrite si tabuľku účtov v [POZIADAVKY.md](POZIADAVKY.md). Nemusíte mať všetky, doplniť ich môžete neskôr.

## 4. Odovzdajte prácu agentovi
Skopírujte mu text z [PROMPT.md](../PROMPT.md) a doplňte adresu z kroku 2. Agent sa vás bude pýtať na izby,
ľudí a zariadenia. Heslá mu do rozhovoru nepíšte. Keď bude niektoré treba, povie vám, čo máte v Proxmoxe otvoriť
a napísať.

## Hlasová jednotka v izbe
Jednotka je mikrofón s reproduktorom, napríklad Home Assistant Voice Preview Edition. Nie je povinná, povely sa dajú
písať aj hovoriť v aplikácii Home Assistant.

**Ako ju pridať.** Zapojte ju do nabíjačky a v Home Assistante ju pridajte podľa jeho pokynov. Potom ju zaraďte do
izby (oblasti), v ktorej stojí, a povedzte to agentovi. Asistentku a citlivosť nastaví dom sám, vaše vlastné voľby
nechá. Keď agent navrhne doplniť profil, potvrďte ho, aby dom v izbe aj hlásil.

**Kam ju dať.**
- Nie vedľa televízora, rádia ani iného reproduktora. Prekričia vás a môžu jednotku zobudiť.
- Na stôl alebo policu, asi vo výške medzi pásom a hlavou sediaceho človeka. Nie k zemi, do skrinky ani za záves.
- Od miesta, odkiaľ na ňu zvyčajne hovoríte, najviac tri až štyri metre a bez prekážky medzi vami.

**Keď nepočuje.**
1. Pozrite, či má prúd a či mikrofón nie je vypnutý prepínačom na jednotke.
2. Povedzte budiace slovo, ktoré má práve zapnuté. Agent vám povie, ktoré to je.
3. Skúste to zblízka. Ak zblízka počuje, presuňte ju bližšie k sebe alebo ďalej od zdroja hluku.
4. Odpojte ju na chvíľu od napájania a znova zapojte.
5. Ak stále nič, povedzte agentovi. Keď budete chcieť, prehrá na nej skúšobný zvuk. Bez vášho súhlasu ho neprehrá.

## Dvere, brána a alarm hlasom
Hlas ani AI vám dom nikdy neotvoria samy. Smú o to len požiadať a rozhodnete vy.

1. Poviete napríklad „otvor garáž“. Dom odpovie: „Posielam žiadosť do telefónu, potvrďte ju do minúty.“
2. Na telefóne sa ukáže, čo sa má otvoriť a z ktorej miestnosti žiadosť prišla. Ťuknite na **Potvrdiť** alebo
   **Zamietnuť**. Keď neurobíte nič, po minúte žiadosť zanikne a dom to povie v miestnosti, odkiaľ prišla. Povie aj to,
   keď sa žiadosť do telefónu nepodarí poslať.
3. Dom garáž otvorí, po desiatich sekundách sa pozrie, či sa to naozaj stalo, a povie vám to. Vlastník dostane oznam.

Rovnako sa potvrdzuje odomknutie, vypnutie alarmu a zapnutie bojlera, kotla či sauny. Zamknúť, zapnúť alarm, zatvoriť
vodu či plyn alebo vypnúť bojler môžete hneď, bez potvrdenia. Plyn sa hlasom otvoriť nedá nikdy.

**Čo na to treba.** Povedzte agentovi, čoho sa to smie týkať a kto smie potvrdzovať. Každý z nich potrebuje vlastný účet
v Home Assistante a ním prihlásenú aplikáciu Home Assistant v telefóne. Kto telefón nemá, môže mať vnútri tlačidlo; dom
pri ňom najprv povie, o čo ide.

**Vypínače, pri ktorých z mena nevidno, čo ovládajú,** napríklad „Kanál 1“, dom hlasu sám nedá. Raz vám ich vymenuje.
Povedzte agentovi, čo na nich je, on to zapíše.

**Keď nejde internet,** upozornenie príde len do telefónu, ktorý je na domácej Wi-Fi a má v aplikácii Home Assistant
zapnuté miestne doručovanie upozornení. Skúste si to vopred: odpojte internet a o niečo požiadajte. Tlačidlo vnútri
funguje aj bez internetu.

**Dvere sa zvnútra musia dať vždy otvoriť mechanicky,** kľučkou alebo otočným gombíkom, bez telefónu, hlasu aj elektriny.
Ak to vaše dvere nedovoľujú, zámok k domu nepripájajte.

## Keď dom povie, že niečo „nereaguje“
„Nereaguje“ znamená, že dom povel poslal, ale zariadenie sa neozvalo alebo sa nezmenilo, takže sa naň nespoliehajte.
Pozrite sa, či má prúd alebo nabitú batériu a či nie je vypnuté vypínačom na stene, potom to skúste znova, a ak to
nepomôže, povedzte agentovi jeho meno.

## Keď je hotovo: domácnosť preberáte vy
1. **Vyskúšajte tri veci.** Agent vám ich navrhne podľa toho, čo máte zapnuté, napríklad rozsvietiť povelom alebo
   rozsvietiť s odpojeným internetom. Povedzte mu pravdu, aj keď niečo nejde. Kým nefungujú tri, inštalácia nie je hotová.
2. **Prečítajte si doklad.** Agent vám dá súbor `odovzdanie.html`. Je v ňom, čo váš dom vie, čo mu povedať, čo je vypnuté,
   kto potvrdzuje dvere a alarm, kde sú zálohy a ako aktualizácie odložiť alebo vypnúť. Vytlačte si ho.
3. **Odoberte agentovi prístup.** Presný postup je v doklade. Keď budete agenta znova potrebovať, prístup mu dáte rovnako
   ako pri inštalácii.
4. **Dajte vedieť hosťom.** K hlasovej jednotke si môžete vytlačiť [kartičku](karticka.html). S menom vašej asistentky vám
   ju dá agent spolu s dokladom.

Domácnosť sa potom každú noc skontroluje sama. Keď niečo nejde dva dni po sebe, napíše vám do Home Assistanta, čo to je a
čo s tým.

## Čo si odložiť
Odložte si to mimo počítača, napríklad vytlačené:
- heslo správcu Proxmox VE,
- obnovovací kód trezora domácnosti, ktorý dostanete pri inštalácii. Bez neho sa po poruche disku heslá domácnosti
  nemusia dať obnoviť a nemá ho nikto iný, ani Redimo,
- prihlásenie k miestu, kde sú zálohy,
- kópiu súboru `/etc/redimo-domov/instalacia.json`, ak ho váš počítač má,
- doklad o odovzdaní.
