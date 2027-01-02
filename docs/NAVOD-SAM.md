# Inštalácia bez agenta

Tento návod je pre vás, keď dom staviate sami, bez agenta AI. Prejdete ním od prázdneho počítača po odovzdaný dom. Agent by robil
presne tie isté príkazy, opisuje ich [NAVOD-AGENT.md](NAVOD-AGENT.md). Čo robí človek aj s agentom, je v
[NAVOD-CLOVEK.md](NAVOD-CLOVEK.md).

**Vývojová verzia.** Použite samostatný počítač, na ktorom nič nepotrebujete: **hneď na začiatku sa vymaže celý jeho disk.**
Zámky, kúrenie a poplachy si najprv vyskúšajte u seba, až potom sa na ne spoliehajte. Počítajte s niekoľkými hodinami.

V príkladoch je vymyslená domácnosť z priečinka `domacnost-vzor/`: Jana (správkyňa), Peter a Ema, počítač na adrese
`192.0.2.50`. Namiesto nich píšte svoje údaje.

## Ako čítať tento návod
Každý krok má päť častí:
- **Čo urobíte:** jednou vetou, načo krok je.
- **Príkaz alebo obrazovka:** čo presne napíšete alebo kde kliknete.
- **Čo máte vidieť:** podľa čoho spoznáte, že je to v poriadku.
- **Keď to nevidíte:** čo urobiť.
- **Ako sa vrátiť:** či a ako sa dá krok vziať späť.

Použijete tri okná:
- **Shell počítača.** V Proxmoxe vľavo vyberte svoj počítač (`redimo-domov`) a vpravo hore Shell. Ste v ňom prihlásení ako správca.
  Vždy najprv napíšte `cd /opt/redimo-domov`, všetky príkazy `bin/domov` sa spúšťajú odtiaľ.
- **Konzola stroja mozog.** V Proxmoxe vyberte stroj `redimo-domov-mozog` a záložku Console. Sem píšete heslá, kľúče a obnovovacie
  kódy. Prihlasovať sa netreba. Vkladaná hodnota sa neukazuje a program si ju pýta dvakrát.
- **Home Assistant** v prehliadači na adrese, ktorú vypíše krok `01-stroje`.

Text do okna Proxmoxu vložíte klávesmi Ctrl+Shift+V, na Macu Cmd+V, alebo pravým tlačidlom myši.

### Čo vám povie program
- `bin/domov dalsi` povie, čo teraz: ktorý krok spustiť, čo opraviť, alebo čo máte urobiť vy. Keď neviete ako ďalej, spustite ho.
- `bin/domov kroky` ukáže všetky kroky: ✓ hotový, ✗ nehotový, … čaká.
- `bin/domov sprav <krok>` krok urobí a na konci ho sám skontroluje. Dá sa zopakovať, cudzie údaje neprepíše.
- `bin/domov over <krok>` len skontroluje, nič nemení.
- Riadok so ✓ je v poriadku. Pri ✗ je za slovom „Rada“ čo opraviť, za slovami „Treba človeka“ čo máte urobiť vy.
- Číslo výsledku zistíte hneď po príkaze cez `echo $?`: 0 v poriadku, 1 treba niečo opraviť, 2 chybné použitie alebo práve beží
  iný krok, 3 čaká sa už len na vás.

### Dlhé kroky
Kroky `01-stroje`, `02-mozog`, `04-ha`, `06-domacnost`, `08-hlas`, `09-moduly`, `10-agenti`, `13-odovzdanie` a prvá záloha trvajú
minúty. Okno Shell nechajte otvorené. Ak sa bojíte, že sa zavrie, spustite krok tak, aby bežal aj bez okna, a výsledok si
pozrite neskôr (tu pre krok `08-hlas`):
```
nohup sh -c 'bin/domov sprav 08-hlas; echo "Kód $?"' > /root/krok.log 2>&1 < /dev/null &
tail -n 30 /root/krok.log
```
Krok je hotový, keď je v poslednom riadku „Kód“. Kým nie je, zopakujte len `tail`, nie krok.

## Príprava
### Počítač
**Čo urobíte:** pripravíte počítač na inštaláciu.
**Príkaz alebo obrazovka:** vyberte počítač podľa [POZIADAVKY.md](POZIADAVKY.md) a pripojte ho káblom k routeru. Čo je na jeho
disku, si odložte inam; disky, ktoré nechcete zmazať, odpojte. Hneď po zapnutí otvorte nastavenie počítača (zvyčajne kláves Delete,
F2, F10 alebo Esc), zapnite Intel VT-x, AMD-V alebo SVM (Enabled) a zmenu uložte.
**Čo máte vidieť:** pri voľbe virtualizácie je Enabled.
**Keď to nevidíte:** voľba môže byť v časti Advanced, CPU alebo Security. Návod k doske nájdete u výrobcu počítača.
**Ako sa vrátiť:** voľbu môžete kedykoľvek vypnúť, nič sa tým nezmaže.

### Proxmox VE
**Čo urobíte:** nainštalujete systém, v ktorom pobežia tri stroje domácnosti ([integrácia Proxmox](integracie/proxmox.md)).
**Príkaz alebo obrazovka:** na inom počítači si z proxmox.com stiahnite Proxmox VE 9 (`.iso`) a programom balenaEtcher ho zapíšte
na USB kľúč. Počítač spustite z kľúča a zvoľte inštaláciu. Vyberte disk (**celý sa prepíše**), krajinu a časové pásmo. Zadajte
heslo správcu a e-mail, heslo si uložte. Pri sieti zadajte názov `redimo-domov.home.arpa` a ponúknutú adresu si zapíšte. V routeri
ju počítaču rezervujte. Po reštarte vyberte kľúč a na inom počítači otvorte `https://ADRESA:8006`, napríklad
`https://192.0.2.50:8006`.
**Čo máte vidieť:** prehliadač upozorní na certifikát, je to v poriadku, počítač ho vydal sám sebe. Potom prihlásenie, kde zadáte
meno `root` a heslo správcu.
**Keď to nevidíte:** skontrolujte, že počítač je zapnutý a na kábli, a adresu. Tú ukazuje aj obrazovka počítača po štarte.
**Ako sa vrátiť:** inštaláciu zopakujete z USB kľúča. Disk sa pri tom znova celý vymaže.

### Súbory Redimo Domov
**Čo urobíte:** stiahnete program priamo na počítač.
**Príkaz alebo obrazovka:** v Shell počítača napíšte (jeden príkaz na dva riadky):
```
mkdir /opt/redimo-domov && curl -fsSL https://github.com/Redimo-sk/redimo-domov/archive/refs/heads/main.tar.gz \
  | tar -xz --strip-components=1 -C /opt/redimo-domov
cd /opt/redimo-domov
cat VERZIA
```
Adresa musí byť presne `https://github.com/Redimo-sk/redimo-domov`, iná nie je naša.
**Čo máte vidieť:** po `cat VERZIA` číslo verzie, napríklad `2026.12.12`. Je to vývojová verzia bez podpisu.
**Keď to nevidíte:** keď `mkdir` povie, že priečinok už je, nič neprepisujte a zistite, odkiaľ sa tam vzal. Keď sa sťahovanie
prerušilo, zmažte len priečinok, ktorý ste práve vytvorili, `rm -r /opt/redimo-domov`, a zopakujte to.
**Ako sa vrátiť:** pred krokom `01-stroje` stačí priečinok zmazať. Po inštalácii ho nemažte, spúšťajú sa z neho aktualizácie a
nočná kontrola.

### Nastavenie inštalácie (nepovinné)
**Čo urobíte:** nič, ak vám stačí, že veľkosť strojov sa vyberie podľa pamäte a adresy pridelí router.
**Príkaz alebo obrazovka:** súbor `/etc/redimo-domov/instalacia.json` na začiatku netreba. Použijete ho až v kroku `12-zalohy`.
**Čo máte vidieť:** `bin/domov kroky` vypíše zoznam krokov.
**Keď to nevidíte:** `bin/domov` sa spúšťa len z priečinka `/opt/redimo-domov`. Keď povie, že nemá právo spustiť sa, napíšte
`chmod 755 bin/domov`.
**Ako sa vrátiť:** netreba.

Zoznam integrácií, ktoré dom pozná, a návod ku každej vypíše `bin/domov navod`. Návod k jednej ukáže `bin/domov navod <kľúč>`.

## Kroky inštalácie
Kroky idú v tomto poradí. Odovzdanie `13-odovzdanie` je posledné, po krokoch 14 až 17.

### Krok `00-pripravenost`: pripravenosť počítača
**Čo urobíte:** overíte procesor, pamäť, Proxmox, miesto na disku, sieť, internet a hodiny.
**Príkaz alebo obrazovka:** `bin/domov sprav 00-pripravenost`
**Čo máte vidieť:** riadky so ✓, medzi nimi „Proxmox VE verzia 9.“, „Sieťový most vmbr0 existuje a má adresu.“, „Počítač má
internet.“ a „Hodiny sú synchronizované.“
**Keď to nevidíte:** urobte, čo je pri ✗ za slovom Rada alebo Treba človeka. Málo pamäte pri 16 GB: v nastavení počítača znížte
pamäť pre grafiku. Hodiny: `timedatectl set-ntp true`. Internet: skontrolujte router a kábel. Potom krok zopakujte.
**Ako sa vrátiť:** krok nič nemení.

### Krok `01-stroje`: tri stroje
**Čo urobíte:** počítač stiahne a overí obrazy a vytvorí stroje `ha`, `mozog` a `agenti`. Trvá asi 6 minút.
**Príkaz alebo obrazovka:** `bin/domov sprav 01-stroje`, potom každých pár minút `bin/domov over 01-stroje`.
**Čo máte vidieť:** v Proxmoxe vľavo stroje `redimo-domov-ha`, `redimo-domov-mozog` a `redimo-domov-agenti`. Kontrola vypíše
ich adresy a MAC aj adresu Home Assistanta, napríklad `http://192.0.2.51`. Tieto adresy v routeri strojom rezervujte.
**Keď to nevidíte:** Home Assistant pri prvom štarte sťahuje asi 1 GB a môže to trvať aj 20 minút. Keď ani po hodine nemá adresu,
otvorte v Proxmoxe stroj `redimo-domov-ha`, záložku Console, a pozrite, čo píše. Bez rezervácie adries sa dá pokračovať.
**Ako sa vrátiť:** krok sa dá zopakovať, hotové stroje neprepíše. Stroje ručne nemažte. Celé od začiatku znamená novú inštaláciu
Proxmoxu.

### Krok `02-mozog`: základ stroja mozog
**Čo urobíte:** na stroj `mozog` sa nainštaluje systém, databáza, úložisko pamäte a brána modelov. Trvá asi 4 minúty.
**Príkaz alebo obrazovka:** `bin/domov sprav 02-mozog`
**Čo máte vidieť:** riadky so ✓.
**Keď to nevidíte:** keď kontrola hlási rozrobené balíky, krok zopakujte, dokončí ich. Pri chýbajúcom internete počkajte a zopakujte.
**Ako sa vrátiť:** krok sa dá zopakovať.

### Krok `03-trezor`: trezor domácnosti
**Čo urobíte:** na stroji `mozog` vznikne trezor na heslá a kľúče. Obnovovací kód trezora máte len vy.
**Príkaz alebo obrazovka:** `bin/domov sprav 03-trezor`. Keď skončí s „Treba človeka“, otvorte konzolu stroja mozog a napíšte
`domov-trezor obnovovaci-kluc`. Kód si celý odpíšte, potom na výzvu prepíšte jeho poslednú skupinu znakov. Potom v Shell
zopakujte `bin/domov sprav 03-trezor`.
**Čo máte vidieť:** kód z obrazovky zmizne po potvrdení a krok má všade ✓.
**Keď to nevidíte:** keď príkaz v konzole skončí bez potvrdenia, zadajte ho znova a skontrolujte, že máte odpísaný kód, ktorý vidíte
teraz.
**Ako sa vrátiť:** kód sa späť nevezme. Odložte ho mimo domu, bez neho sa po poruche disku heslá nemusia dať obnoviť.

### Krok `04-ha`: Home Assistant
**Čo urobíte:** vytvoríte si účet správcu v Home Assistante a dáte domu prístupový token ([integrácia Home Assistant](integracie/home_assistant.md)).
**Príkaz alebo obrazovka:** `bin/domov sprav 04-ha` najprv povie, že čaká na vás. V prehliadači otvorte adresu Home Assistanta a
vytvorte si účet správcu. Kliknite vľavo dole na svoje meno, záložku Zabezpečenie, a celkom dole vytvorte dlhodobý prístupový token
(Long-lived access token). Skopírujte ho hneď. V konzole stroja mozog napíšte `domov-trezor vloz HA_TOKEN` a vložte ho dvakrát.
V Shell zopakujte `bin/domov sprav 04-ha`.
**Čo máte vidieť:** riadky so ✓. V Home Assistante sú v časti Nastavenia, Doplnky aj Mosquitto a SSH.
**Keď to nevidíte:** keď krok povie, že token neplatí, vytvorte nový a vložte ho znova.
**Ako sa vrátiť:** token zrušíte na tej istej záložke Zabezpečenie. Potom vložte nový, inak dom nefunguje.

Hneď potom si do telefónu nainštalujte aplikáciu Home Assistant a prihláste sa tým istým účtom na tej istej adrese. Povoľte upozornenia
([integrácia aplikácie](integracie/ha_aplikacia.md)). Bez nej nemáte čím potvrdzovať a dom vám nemá kam písať.

### Krok `05-ucty`: účty AI
**Čo urobíte:** rozhodnete, či chcete voľný rozhovor s asistentkou. Bez účtu AI dom rozumie bežným povelom a krok prejde tiež.
**Príkaz alebo obrazovka:** bez účtu: `bin/domov sprav 05-ucty`. S účtom: kľúč API si vytvorte u poskytovateľa, v konzole stroja
mozog napíšte napríklad `domov-trezor vloz MISTRAL_API_KEY` (alebo `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`) a
potom `bin/domov sprav 05-ucty`. Čo všetko účet dostane, je v [integrácii Účty AI](integracie/ucty_ai.md).
**Čo máte vidieť:** riadky so ✓. S účtom aj to, že účet pri skúške odpovedal. Skúška stojí zlomok centa.
**Keď to nevidíte:** keď účet neodpovedal, vybavte u poskytovateľa nový kľúč, kredit alebo limit a krok zopakujte.
**Ako sa vrátiť:** v konzole stroja mozog `domov-trezor odober MISTRAL_API_KEY`, potom `bin/domov sprav 05-ucty` a po kroku
`08-hlas` aj `bin/domov sprav 08-hlas`.

### Krok `06-domacnost`: profil domácnosti
**Čo urobíte:** dom z Home Assistanta navrhne profil: ľudí, izby, zariadenia a moduly. Vy ho skontrolujete, doplníte a prijmete.
Potom založíte domácnosť. Celé to trvá najdlhšie, pokojne si na to vyhraďte hodinu.
**Príkaz alebo obrazovka:**
1. V Home Assistante pridajte zariadenia a zaraďte ich do izieb (oblastí). Oblasti, ktoré doma nemáte, zmažte, jedna však ostať musí.
2. `bin/domov sprav 06-domacnost`. Skončí s tým, že čaká na vás.
3. `bin/domov over 06-domacnost` vypíše otázky, najviac dvanásť, a pri každej súbor a pole, kam patrí odpoveď.
4. Číslo stroja mozog je v Proxmoxe vľavo pri jeho mene, alebo ho ukáže `cat /var/lib/redimo-domov/stroje.json`. Ďalej je to
   `ČÍSLO`. Súbor návrhu upravíte tak, že ho skopírujete k sebe, upravíte v editore nano a vrátite späť:
   ```
   pct exec ČÍSLO -- cat /etc/kardea/domacnost-navrh/domacnost.json > /root/domacnost.json
   nano /root/domacnost.json
   pct exec ČÍSLO -- tee /etc/kardea/domacnost-navrh/domacnost.json < /root/domacnost.json > /dev/null
   pct exec ČÍSLO -- python3 -I /opt/kardea/bin/kardea_domacnost.py over /etc/kardea/domacnost-navrh
   rm /root/domacnost.json
   ```
   V nano uložíte klávesmi Ctrl+O a Enter, zavriete Ctrl+X. Rovnako upravíte `miestnosti.json` a `roly.json`. Kópiu vždy zmažte,
   sú v nej mená ľudí.
5. Čo do `domacnost.json` patrí, ukazuje vzor [domacnost-vzor/domacnost.json](../domacnost-vzor/domacnost.json) a opisuje
   [PROFIL.md](PROFIL.md):
   - `osoby`: kto býva doma. Správca má `"rola": "vlastnik"` a v poli `pritomnost` svoju osobu z Home Assistanta (`person.…`).
   - `nazov` a `id` domácnosti, `asistent.meno` (meno asistentky alebo „nech si vyberie sama“), `asistentka.oslovovanie`
     (`vykanie` alebo `tykanie`).
   - `moduly`: čo nechcete, nastavte na `false`. Na závlahu a kamery sa návrh pýta sám.
   - `citlive`: zámky, brány a alarm nechajte `false`, kým nechcete, aby o ne smel hlas požiadať. Aj potom to vždy potvrdí človek
     v telefóne.
6. Posledný príkaz z bodu 4 povie, čo v návrhu ešte nesedí. Keď je v poriadku, `bin/domov prijmi-profil`. Pri mene „nech si
   vyberie sama“ s účtom AI vypíše tri mená a skončí s kódom 1: vybrané meno zapíšte do `asistent.meno`, `vybrala_sama` na `true`
   a príkaz zopakujte.
7. V konzole stroja mozog napíšte `domov-clenovia zaloz`. Zapíše ľudí z profilu a ukáže obnovovací kód domácnosti. Odpíšte si ho a
   potvrďte ako pri trezore. Keď je správcov viac, vyberiete číslom, kto domácnosť zakladá.
8. V Shell zopakujte `bin/domov sprav 06-domacnost`.

**Čo máte vidieť:** po `bin/domov prijmi-profil` vetu „Návrh profilu overený a prijatý do /etc/kardea/domacnost.“ Po bode 8 riadky so ✓.
**Keď to nevidíte:** neplatný návrh sa neprijme a príkaz povie, čo opraviť. Keď je otázok práve dvanásť, po úprave spustite
`bin/domov over 06-domacnost` znova, mohli pribudnúť ďalšie. Hosťa `domov-clenovia zaloz` nezapíše, pridáte ho v Home Assistante
vo formulári Členovia ([CLENOVIA.md](CLENOVIA.md)).
**Ako sa vrátiť:** predošlé profily sa odkladajú na stroji mozog do `/etc/kardea/domacnost-zalohy`. Zmenu urobíte novým návrhom,
časť Zmena profilu neskôr. Obnovovací kód domácnosti sa späť nevezme, odložte ho mimo domu.

### Krok `07-pamat`: pamäť a pripomienky
**Čo urobíte:** nič, dom si pripraví pamäť a pripomienky. Funguje bez internetu aj bez účtu AI.
**Príkaz alebo obrazovka:** `bin/domov sprav 07-pamat`
**Čo máte vidieť:** riadky so ✓.
**Keď to nevidíte:** urobte, čo je pri ✗, a krok zopakujte.
**Ako sa vrátiť:** čo si asistentka pamätá, ukáže `bin/domov pamat`, zmaže `bin/domov pamat zmaz <číslo>`.

### Krok `08-hlas`: slovenské povely a rozhovor
**Čo urobíte:** dom nastaví miestny prepis a hlas, citlivé zariadenia dá mimo dosahu hlasu a Home Assistant reštartuje. Trvá asi 4 minúty.
**Príkaz alebo obrazovka:** `bin/domov sprav 08-hlas`. Potom v aplikácii Home Assistant otvorte Assist a napíšte alebo povedzte
„zapni svetlo v obývačke“. Celý výpis `bin/domov over 08-hlas` si prečítajte aj s riadkami so ✓.
**Čo máte vidieť:** riadky so ✓ a asistentka odpovie na skúšobnú vetu.
**Keď to nevidíte:**
- Vety, ktoré začínajú „Pozor“ alebo „Neviem“, vybavte: ktorý účet patrí správcovi, čo je na neznámych vypínačoch (zapíšte do
  profilu do `citlive.zariadenia`), kto nemá čím potvrdzovať.
- V Home Assistante otvorte na svojom telefóne Nastavenia, Zariadenia a služby, Redimo Domov, Nastaviť, Môj telefón na
  potvrdzovanie, vyberte ho a potvrďte.
- Keď sa reštart odložil, lebo beží alarm alebo rozhovor, počkajte a krok zopakujte.

**Ako sa vrátiť:** krok sa dá zopakovať. Zmenu citlivých zariadení urobíte v profile a krok spustíte znova.

### Krok `09-moduly`: moduly domácnosti
**Čo urobíte:** dom nasadí zapnuté moduly, poistku teploty, stránku Domov a hlasové jednotky ([MODULY.md](MODULY.md)).
**Príkaz alebo obrazovka:** `bin/domov sprav 09-moduly`, potom `bin/domov over 09-moduly`. Čo modulu chýba, buď doplňte do profilu
(časť Zmena profilu neskôr), alebo modul vypnite, napríklad `bin/domov modul vypni zavlaha`, a krok zopakujte. Čo modul potrebuje,
je v jeho návode `jadro/moduly/<modul>/NAVOD.md` a v zozname `bin/domov navod`.
**Čo máte vidieť:** riadky so ✓. Kontrola vypíše aj budiace slovo hlasovej jednotky.
**Keď to nevidíte:** hlasová jednotka musí byť zapojená a v izbe z profilu. Počúva na slovo, ktoré má zapnuté, aj keď je v profile iné.
**Ako sa vrátiť:** `bin/domov modul vypni <modul>` a `bin/domov sprav 09-moduly`. Zapnete ho `bin/domov modul zapni <modul>`.

### Krok `10-agenti`: pracovisko agenta domácnosti
**Čo urobíte:** rozhodnete, či chcete agenta, ktorý dom neskôr zlepšuje. Bez neho dom funguje rovnako.
**Príkaz alebo obrazovka:** nechcete: `bin/domov modul vypni agenti` a `bin/domov sprav 10-agenti`. Chcete: postup je v
[integrácii Agent domácnosti](integracie/agent_domacnosti.md).
**Čo máte vidieť:** riadky so ✓. S vypnutým modulom krok nič nerobí.
**Keď to nevidíte:** `bin/domov over 10-agenti` povie slovami, čo chýba. Kód 3 po `bin/domov agent claude` znamená, že sa čaká na
vaše prihlásenie v `domov-agent`.
**Ako sa vrátiť:** `bin/domov modul vypni agenti` zavrie agentovi cestu do domu hneď.

### Krok `11-kanal`: kanál do Redimo ID
**Čo urobíte:** nič. Podpora v tejto verzii ešte nebeží, modul `kanal` nechajte vypnutý ([integrácia Podpora](integracie/kanal.md)).
**Príkaz alebo obrazovka:** `bin/domov sprav 11-kanal`. Keď ho `bin/domov dalsi` stále ponúka, `bin/domov modul vypni kanal`.
**Čo máte vidieť:** s vypnutým modulom krok prejde.
**Keď to nevidíte:** skontrolujte, že modul je vypnutý: `bin/domov suhlas kanal nie`.
**Ako sa vrátiť:** netreba.

### Krok `12-zalohy`: denná záloha a skúška obnovy
**Čo urobíte:** vyberiete, kam sa bude domácnosť zálohovať: iný disk, sieťový disk alebo USB disk, nikdy nie disk, na ktorom bežia
stroje ([integrácia Miesto na zálohy](integracie/ulozisko_zaloh.md), [ZALOHY.md](ZALOHY.md)). Trvá asi 25 minút.
**Príkaz alebo obrazovka:**
1. V Proxmoxe Datacenter, Storage, Add. Sieťový disk je NFS alebo SMB/CIFS, pripojený disk Directory. Pri Content zvoľte Backup a
   ako ID napíšte napríklad `zalohy`. Nový disk sa naformátuje a všetko na ňom sa zmaže. Pri USB disku a inom priečinku potom v Shell
   `pvesm set zalohy --is_mountpoint yes`.
2. Názov zapíšte do nastavenia inštalácie. Najprv pozrite, či súbor je: `cat /etc/redimo-domov/instalacia.json`. Keď nie je,
   `mkdir -p /etc/redimo-domov` a `nano /etc/redimo-domov/instalacia.json` a napíšte `{"zalohy": {"ulozisko": "zalohy"}}`. Keď je,
   pridajte doň len časť `"zalohy": {"ulozisko": "zalohy"}`.
3. `bin/domov sprav 12-zalohy`. Skončí s tým, že chýba prvá záloha.
4. V Proxmoxe Datacenter, Backup, označte úlohu a Run now. Keď záloha skončí, `bin/domov skus-obnovu`.
5. `bin/domov over 12-zalohy`.

**Čo máte vidieť:** po bode 5 riadky so ✓.
**Keď to nevidíte:** disk, na ktorom bežia stroje, krok odmietne. Skúška obnovy potrebuje 4 GB voľnej pamäte: na ten čas vypnite v
Proxmoxe stroj `redimo-domov-agenti` a potom ho zapnite. Keď nemáte kam zálohovať a beriete na vedomie, že pri poruche disku prídete
o nastavenie, pamäť aj heslá, `bin/domov zalohy odlozit`.
**Ako sa vrátiť:** odloženie zruší `bin/domov zalohy pokracovat`. Zálohy zmažete v Proxmoxe na úložisku.

### Krok `14-siet`: sieť domácností
**Čo urobíte:** nič, do siete sa zatiaľ vstupuje len na pozvánku ([integrácia Sieť domácností](integracie/siet_domacnosti.md)).
**Príkaz alebo obrazovka:** `bin/domov sprav 14-siet`. Bez pozvánky sa na nič nepýta a nič nespustí.
**Čo máte vidieť:** riadky so ✓.
**Keď to nevidíte:** keď sa krok pýta na rozhodnutie, prečítajte si celý text `bin/domov siet stav`. Súhlas: `bin/domov siet suhlasim`.
Nesúhlas: `bin/domov modul vypni siet`.
**Ako sa vrátiť:** `bin/domov modul vypni siet`, kedykoľvek a hneď.

### Krok `15-aplikacia`: server aplikácie
**Čo urobíte:** nič, dom spustí server vlastnej aplikácie v domácej sieti ([integrácia Aplikácia Redimo Domov](integracie/aplikacia_redimo.md)).
**Príkaz alebo obrazovka:** `bin/domov sprav 15-aplikacia`
**Čo máte vidieť:** riadky so ✓.
**Keď to nevidíte:** urobte, čo je pri ✗, a krok zopakujte.
**Ako sa vrátiť:** telefón odhlási `bin/domov aplikacia odhlas <číslo>`.

### Krok `16-git`: Git domu
**Čo urobíte:** nič, dom si začne viesť históriu doplnkov. Kópiu u hostiteľa si môžete pripojiť neskôr ([integrácia Git](integracie/git_hostitel.md)).
**Príkaz alebo obrazovka:** `bin/domov sprav 16-git`
**Čo máte vidieť:** riadky so ✓.
**Keď to nevidíte:** urobte, čo je pri ✗, a krok zopakujte. Pripomienku hostiteľa vysvetlí `bin/domov git stav`.
**Ako sa vrátiť:** kópiu u hostiteľa odpojí `bin/domov git odpoj`.

### Krok `17-sluzby`: rozhranie pre služby
**Čo urobíte:** nič, dom pripraví rozhranie pre služby v domácej sieti ([integrácia Služby](integracie/sluzby.md)).
**Príkaz alebo obrazovka:** `bin/domov sprav 17-sluzby`
**Čo máte vidieť:** riadky so ✓.
**Keď to nevidíte:** urobte, čo je pri ✗, a krok zopakujte.
**Ako sa vrátiť:** pripojenú službu odpojí `bin/domov sluzba odober <meno>`.

### Krok `13-odovzdanie`: odovzdanie domácnosti
**Čo urobíte:** dom sa celý skontroluje, zapne nočnú kontrolu a podľa vašej voľby aktualizácie a pripraví doklad. Vy vyskúšate
tri veci.
**Príkaz alebo obrazovka:**
1. Vyberte aktualizácie: `bin/domov suhlas aktualizacie vsetky`, `bin/domov suhlas aktualizacie bezpecnostne` alebo
   `bin/domov suhlas aktualizacie ziadne` ([integrácia Aktualizácie](integracie/aktualizacie.md)).
2. `bin/domov sprav 13-odovzdanie`.
3. `bin/domov skus-s-clovekom` navrhne tri veci. Vyskúšajte ich po jednej a výsledok zapíšte pravdivo, napríklad
   `bin/domov skus-s-clovekom povel ano` alebo `bin/domov skus-s-clovekom povel nie svetlo ostalo tmavé`. Čo sa vyskúšať nedá,
   nahraďte vecou zo zoznamu náhradných.
4. Doklad si prečítajte v Shell príkazom `less /etc/redimo-domov/odovzdanie.md` (koniec klávesom q). Verziu na tlač si skopírujete
   do svojho počítača: v jeho termináli, vo Windows v PowerShelli, napíšte `scp root@192.0.2.50:/etc/redimo-domov/odovzdanie.html .`
   s adresou svojho počítača a heslom správcu. Rovnako `karticka.html` pre hostí.
5. `bin/domov suhlas` ukáže otázky novej verzie. Odpovedzte na každú `bin/domov suhlas <vec> ano` alebo `nie`.
6. `bin/domov over 13-odovzdanie`.

**Čo máte vidieť:** po bode 3 vetu „Skúška s človekom je hotová, tri veci fungovali.“ Po bode 6 v poslednom riadku, že dom je odovzdaný,
a číslo výsledku 0.
**Keď to nevidíte:** pri ✗ je rada. Vety „Nedokončené, odovzdanie to nezdrží“ si prečítajte, inštaláciu nezastavia. Keď kontrola
nájde cudzí prístup, ukáže ho `bin/domov pristup`; vlastný kľúč potvrdíte `bin/domov pristup moj <odtlačok>`. Keď nejde internet,
počkajte a kontrolu zopakujte.
**Ako sa vrátiť:** keď zmeníte moduly, účty AI alebo zálohy, spustite `bin/domov sprav 13-odovzdanie` znova.

Na konci zmeňte heslo správcu, ak ho poznal ešte niekto: v Shell príkazom `passwd`. Čo si odložiť mimo počítača, je v
[NAVOD-CLOVEK.md](NAVOD-CLOVEK.md), časť Čo si odložiť.

## Po inštalácii
### Zmena profilu neskôr
Návody modulov často píšu „povedzte svojmu agentovi, zapíše to do profilu“. Sami to urobíte takto:
1. Po novej izbe alebo zariadení `bin/domov navrh-profilu`, pri inej zmene `bin/domov navrh-profilu --uprav`. Návrh vznikne v
   `/etc/kardea/domacnost-navrh` na stroji mozog, aj s vlastnými súbormi modulov v priečinku `moduly`.
2. `bin/domov over 06-domacnost` povie, na čo sa návrh pýta.
3. Súbor upravte rovnako ako v kroku `06-domacnost`, bod 4, napríklad `roly.json` alebo `moduly/hudba.json`. Súbor, ktorý v návrhu
   ešte nie je, vytvorí ten istý príkaz `tee`. Kontrolu `kardea_domacnost.py over` spustite vždy.
4. `bin/domov prijmi-profil`, potom `bin/domov sprav 08-hlas` a `bin/domov sprav 09-moduly`, po odovzdaní aj
   `bin/domov sprav 13-odovzdanie`.

Kým návrh neprijmete, platí doterajší profil. Úlohy a práva ľudí po založení domácnosti nemeníte v profile, ale v Home Assistante vo
formulári Členovia ([CLENOVIA.md](CLENOVIA.md)).

### Čo v iných návodoch robí agent a ako to urobíte sami
| Návod hovorí | Bez agenta |
|---|---|
| hlasovú jednotku povedzte agentovi | zaraďte ju v Home Assistante do izby, v profile jej izbe doplňte `satelit` (Zmena profilu neskôr) |
| skúšobný zvuk na jednotke prehrá agent | v Shell `pct exec ČÍSLO -- /opt/kardea/bin/kardea_ha_satelity.py nastav --skuska IZBA` s číslom stroja mozog a izbou z profilu |
| čo je na vypínačoch, povedzte agentovi | zapíšte to do profilu do `citlive.zariadenia` (Zmena profilu neskôr) |
| roly, stanice rádia a nastavenia modulov zapíše agent | Zmena profilu neskôr; čo modul potrebuje, je v `jadro/moduly/<modul>/NAVOD.md` |
| staré snímky kamier zmaže agent | v Home Assistante Médiá, priečinok `redimo_domov`, `kamery`; postup v ponuke je neoverený ([integrácia Kamery](integracie/kamery.md)) |
| zariadenie nereaguje, povedzte agentovi jeho meno | skontrolujte prúd, batériu a vypínač, potom `bin/domov over 09-moduly` |
| výber aktualizácií zmení agent | `bin/domov suhlas aktualizacie vsetky`, `bin/domov aktualizacie odlozit 7` a ďalšie v [integrácii Aktualizácie](integracie/aktualizacie.md) |
| doklad o odovzdaní vám dá agent | krok `13-odovzdanie`, bod 4 |
| agent vám navrhne tri veci na vyskúšanie | `bin/domov skus-s-clovekom` |
| agent odoberie prístup a povie, ako to overiť | bez agenta cudzí prístup nevzniká; overíte to `bin/domov over 13-odovzdanie` |
| po aktualizácii sa agent pýta na nové možnosti | `bin/domov suhlas` a `bin/domov suhlasy` |

### Keď sa niečo pokazí
1. Prečítajte celé hlásenie aj s radou, opravte príčinu a zopakujte ten istý krok.
2. Tabuľka častých hlásení je na konci [NAVOD-AGENT.md](NAVOD-AGENT.md), časť Keď sa niečo pokazí. Platí rovnako pre vás.
3. Súbory programu neupravujte a kontrolu neobchádzajte. Keď nepomôže nič, napíšte nám cez https://redimo.sk/kontakt/ bez mien,
   adries a hesiel.
