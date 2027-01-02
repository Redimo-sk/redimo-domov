# Redimo Domov

Domácnosť, ktorá rozumie slovenčine. Nie je to jeden server, ale viac oddelených serverov, ktoré spolupracujú. Inštalujú sa na jeden bežný
počítač u vás doma:

| Časť | Čo má robiť |
|---|---|
| **Server Home Assistant** | pozná a ovláda vaše zariadenia |
| **Server mozog** | hlasová asistentka, ktorej dáte meno, pamäť, databáza, trezor na heslá, práva členov a napojenie na AI, ktorú si vyberiete |
| **Server agentov** | oddelené miesto pre agentov AI, ktorí domácnosť vylepšujú |
| **Moduly** | svetlá, budík, kúrenie, odchod z domu, dohľad nad vodou a oknami a ďalšie; zapnete si, čo chcete |
| **Pripojené služby** | ďalšie servery a služby vo vašej sieti, dom ich vidí a stráži, či bežia; prepojenie s aplikáciou BOOBOO TV pre televízor plánujeme |

**Ako dom postaviť.** Sú dve rovnocenné cesty s tými istými príkazmi: sami podľa [docs/NAVOD-SAM.md](docs/NAVOD-SAM.md), alebo s
agentom AI podľa [PROMPT.md](PROMPT.md) a [docs/NAVOD-CLOVEK.md](docs/NAVOD-CLOVEK.md). Bez agenta zatiaľ celý dom ešte nikto
nepostavil. Poradie prác od prázdneho počítača po hotový
dom, s časom a kontrolou každej časti a s tabuľkou všetkých modulov a integrácií, je v
[docs/POSTAVTE-SI-DOM.md](docs/POSTAVTE-SI-DOM.md).

Voliteľne pribudnú podpora, aplikácia a sieť domácností. Ako časti spolupracujú, opisuje
[docs/ARCHITEKTURA.md](docs/ARCHITEKTURA.md).
[Zdrojový kód aplikácie pre Android a návod na zostavenie](jadro/android/README.md) nájdete v priečinku `jadro/android/`.

**Rozhodujete vy.** Zmeny, ktoré agenti pripravia, sa majú nasadiť až po vašom schválení. Samotný hlasový povel neotvorí dvere ani bránu
a nevypne alarm, takú žiadosť musí potvrdiť človek.

> **Vývojová verzia.** Autor projektu potvrdil, že inštalácia prešla aj na skutočnom mieste mimo nášho servera. Zálohu, obnovu
> a samočinné aktualizácie sme skúšali na virtuálnom počítači s ukážkovými zariadeniami. Podrobnosti sú v
> [tabuľke nižšie](#v-akom-stave-sú-časti).
> Vo vašej domácnosti ju treba nastaviť podľa vašich zariadení a zvykov, s agentom AI alebo sami podľa
> [návodu na inštaláciu bez agenta](docs/NAVOD-SAM.md).
> Použite samostatný počítač, na ktorom nič nepotrebujete: **inštalácia vymaže celý jeho disk.** Zámky, kúrenie a poplachy si najprv
> vyskúšajte u seba, až potom sa na ne spoliehajte.

## Čo má vedieť
- **Rozumieť po slovensky.** Bežné povely a otázky aj bez internetu a bez účtu AI, hlasom vtedy menej presne. Na voľný rozhovor treba
  vlastný účet AI, zvyčajne platený.
- **Postarať sa o každodenné veci.** Svetlá, budík, kúrenie, ráno a večer, odchod z domu, pripomienky, nákupný zoznam, minútky,
  upozornenia na vodu, mrazničku, dobehnutú práčku či otvorené okno.
- **Povedať, čo sa deje.** Čo je v dome v neporiadku, čo dnes urobil sám a prečo, a koľko približne stojí AI.
- **Fungovať samostatne.** Na bežnú prevádzku nepotrebuje naše servery ani iné domácnosti.
- **Aktualizovať sa sama.** Aktualizácie si môžete odložiť alebo vypnúť.
- **Vydať vám vaše údaje.** Jedným príkazom si do zašifrovaného súboru vyberiete, čo dom o domácnosti vie. Čo v ňom nie je,
  napríklad záznamy z kamier a história zariadení, vysvetľuje [docs/UDAJE.md](docs/UDAJE.md).
- **Zlepšovať sa s ostatnými.** Domácnosti si budú môcť vymieňať skúsenosti a vylepšenia. Každý text najprv schváli človek.

## V akom stave sú časti
| Časť | Stav |
|---|---|
| Inštalátor po krokoch, trezor na heslá, profil domácnosti | inštalácia prešla aj na skutočnom mieste mimo nášho servera, potvrdil to autor projektu; podrobný záznam z nej zatiaľ nemáme. Na virtuálnom počítači s už nainštalovaným Proxmoxom prešiel inštaláciu až po odovzdanie domu agent AI, ktorý od nás dostal len tento repozitár a adresu počítača. Kroky človeka robil program, zariadenia boli ukážkové a telefón, router, hlasovú jednotku ani účet AI sme nepripájali. Trvalo to asi hodinu, vy rátajte s dlhším časom |
| Záloha, obnova a návrat domu po výpadku prúdu | vyskúšané na tom istom virtuálnom počítači, aj keď prúd vypadol uprostred zálohy |
| Slovenské povely, hlásenia, svetlá, budík, kúrenie, ráno a večer, odchod, dohľad, pamäť asistentky, súhrn dňa, nákupný zoznam, minútky, vzduch, televízor, hudba, závlaha, kamery, spotrebiče, opakované pripomienky, členovia domácnosti, „čo je v neporiadku“, náklady na AI, bežné otázky bez účtu AI, jas a farba svetiel hlasom | vyskúšané v Home Assistante s vymyslenými zariadeniami; so svojimi ich vyskúšajte pred bežným používaním |
| Hlas s účtom AI | prirodzený hlas je vyskúšaný s programom, ktorý účet AI nahrádzal; autor projektu potvrdil, že hlas so skutočným účtom AI prešiel pri skutočnej inštalácii mimo nášho servera, podrobný záznam nemáme |
| Potvrdzovanie dverí, brány a alarmu v aplikácii Home Assistant | vyskúšané v Home Assistante s vymyslenými zariadeniami; na skutočnom telefóne prešli dvere a alarm pri skutočnej inštalácii mimo nášho servera, potvrdil to autor projektu, podrobný záznam nemáme; bránu na skutočnom telefóne doložiť nevieme |
| Agent AI, ktorý v domácnosti ostáva a navrhuje zmeny | napísané, krok inštalácie prešiel, skutočný agent AI v ňom ešte nepracoval |
| Samočinné aktualizácie | Pri inštalácii si vyberiete, ktoré aktualizácie si dom nainštaluje sám bez ďalšieho pýtania: všetky, len bezpečnostné alebo žiadne. Pri prvých dvoch voľbách sa raz za hodinu pozrie na GitHub, či je nové podpísané vydanie. Počas aktualizácie môže byť ovládanie domu na chvíľu nedostupné, pri zlyhaní sa dom sám vráti na predošlú verziu. Vyskúšané na virtuálnom počítači. |
| Výpis údajov domácnosti | vyskúšané na virtuálnom počítači |
| Podpora cez Redimo ID | napísané, ešte nebeží |
| Sieť domácností | dva naše skúšobné domy si v nej 25. 12. 2026 vymenili správy, aj keď bol jej hlavný server vypnutý; zatiaľ sa do nej vstupuje len na pozvánku a požiadať o ňu sa ešte nedá |
| Pripojené služby a servery | krok inštalácie prešiel, so skutočnou službou ešte nie |
| Vlastná aplikácia Redimo Domov do telefónu a na tablet na stene | obrazovky, prihlásenie, zámok, PIN na tablete, správy a zdieľanie polohy sú vyskúšané s domom na virtuálnom počítači programom, ktorý telefón nahrádzal. Balík pre Android ešte nevydávame, čaká ho skúška na skutočnom telefóne. Funguje len v domácej sieti. Žiadosti na potvrdenie dverí a alarmu chodia do bežnej aplikácie Home Assistant |
| Film, scény, pomalé zhasínanie, hudba vo viacerých izbách, tipy na filmy, režim hostí, volanie o pomoc, strop kúrenia, stráž počítača a prehľad limitov AI | overené skúškami kódu a aktualizáciou domu na virtuálnom počítači, so skutočnými zariadeniami ešte nie |
| Návody na jednotlivé zapojenia a na stavbu domu bez agenta | napísané, celý dom podľa nich ešte nikto nepostavil |
| Portál | pripravujeme |

## Čo si pozrieť
| Chcem | Dokument |
|---|---|
| vedieť, v akom poradí dom postaviť a čo sa dá vynechať | [docs/POSTAVTE-SI-DOM.md](docs/POSTAVTE-SI-DOM.md) |
| rozumieť, ako je to postavené | [docs/ARCHITEKTURA.md](docs/ARCHITEKTURA.md) |
| vedieť, aký počítač a účty bude treba | [docs/POZIADAVKY.md](docs/POZIADAVKY.md) |
| postaviť domácnosť s agentom AI; **vymaže sa pri tom celý disk počítača** | [PROMPT.md](PROMPT.md) a [docs/NAVOD-AGENT.md](docs/NAVOD-AGENT.md) |
| vedieť, čo pri tom urobí človek | [docs/NAVOD-CLOVEK.md](docs/NAVOD-CLOVEK.md) |
| postaviť domácnosť sám, bez agenta; **vymaže sa pri tom celý disk počítača** | [docs/NAVOD-SAM.md](docs/NAVOD-SAM.md) |
| pripojiť zariadenia, účty a služby, s návodom ku každej | [docs/integracie/README.md](docs/integracie/README.md) |
| vybrať servery, ich veľkosť a rozdelenie služieb | [Návod a dve zostavy](docs/SERVERY.md) |
| pripraviť samostatný dom bez účtu AI a overiť jeho pripojenie | [docs/SAMOSTATNY-UZOL.md](docs/SAMOSTATNY-UZOL.md) |
| poznať sieť domácností | [docs/SIET.md](docs/SIET.md) |
| pripojiť vlastnú službu alebo server v domácej sieti | [docs/SLUZBY.md](docs/SLUZBY.md) |

Dokumenty opisujú, ako má Redimo Domov fungovať. Viaceré sú návrhy a do verzie 1.0 sa môžu zmeniť.

## Súkromie
- Vaša domácnosť neposiela Redimu rozhovory, zvuk ani obraz.
- Ak si pripojíte účet AI, jeho poskytovateľ spracúva podľa svojich podmienok vety, ktorým dom sám nerozumie, celý ten rozhovor, názov
  domácnosti, oslovenia ľudí a názvy zariadení. Keď to na odpoveď treba, dostane aj stav zariadenia alebo zapamätanú vetu.
- Zvuk hlasových povelov ostáva doma. Poskytovateľ AI ho dostane, len keď povolíte prepis reči cez svoj účet. Osobitný súhlas treba aj
  na prirodzený hlas, vtedy dostane text odpovedí a hlásení, a na krátky súhrn dňa, v ktorom je aj to, kto je doma. Všetko vymenúva
  [docs/UDAJE.md](docs/UDAJE.md).
- Agent AI, ktorý dom stavia, má počas práce prístup k počítaču. Čo pritom číta, spracúva jeho poskytovateľ. Po inštalácii mu
  prístup odoberiete.
- Podpora je na začiatku vypnutá. Keď si ju zapnete, Redimo dostane vašu otázku, číslo verzie, dotknutú časť, čo ste už skúsili, záznam
  o chybe bez osobných údajov a internetovú adresu, z ktorej sa pripájate. Každú otázku pred odoslaním vidíte a schválite. Samo smie odísť
  len to, či sa podarila aktualizácia, a len ak to raz povolíte.
- Sieť domácností sa zapne, len keď s ňou súhlasíte, a vypnúť ju môžete kedykoľvek. Text do nej odíde, až keď schválite jeho presné
  znenie. Potom ho majú všetky domácnosti v sieti aj Redimo a späť sa spoľahlivo vziať nedá. Samy odchádzajú len technické správy bez
  vášho textu. Vašu internetovú adresu ostatné domácnosti nevidia, kým si sami nezapnete priame spojenie. Vidia ju servery Redima, cez
  ktoré sa dom pripája. Ako dlho môže ostať v ich záznamoch, hovorí [návod](docs/NAVOD-CLOVEK.md#sieť-domácností).

Podrobne to opisujú [docs/KANAL.md](docs/KANAL.md) a [docs/SIET.md](docs/SIET.md).

## Licencia
Kód je pod licenciou [GNU AGPL verzie 3](LICENSE) s [dodatkami](ADDITIONAL-TERMS.md). Stručne:
- môžete ho používať, skúmať, upravovať aj šíriť,
- kto upravenú verziu šíri alebo ju ponúka cez sieť, dá jej používateľom zdrojový kód, uvedie pôvodného autora a označí, že je upravená,
- licencia vám nedáva právo použiť názvy REDIMO a Redimo Domov pre vlastné produkty ([TRADEMARKS.md](TRADEMARKS.md)),
- program je bez záruky.

Toto je len zhrnutie, platí znenie licencie. Použité súčasti a ich licencie uvádza [SUCASTI.json](SUCASTI.json).

Redimo Domov je samostatný projekt. Home Assistant, Proxmox a ďalšie názvy patria svojim vlastníkom, ktorí s ním nie sú spojení.

## Kto za tým stojí
Redimo Domov vyvíja [Redimo.sk](https://redimo.sk), autora uvádza [NOTICE](NOTICE). Pripomienky a otázky nám napíšte cez
https://redimo.sk/kontakt/. Bezpečnostnú chybu nahláste podľa [SECURITY.md](SECURITY.md).

**English:** Redimo Domov is a smart home that understands Slovak. It runs on one PC and combines Home Assistant, a household core
with a voice assistant, memory and a password vault, and a separate workspace for AI agents. This is a development version. The
installation has run on a virtual PC on our server, and the project author confirmed that it also succeeded at a real site outside our
server. Set it up for your own devices and habits. Use a spare computer: the installation erases its whole disk.
