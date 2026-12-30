# Architektúra Redimo Domov

## Čo to je
Redimo Domov je domácnosť, ktorá rozumie slovenskej reči, stará sa o rutiny a sama sa kontroluje. Skladá sa z Home Assistanta,
hlasovej asistentky a agenta AI, ktorý jej na želanie navrhuje zmeny. Programy domácnosti bežia doma. Voľný rozhovor a prácu agenta
spracúva poskytovateľ AI, ktorého si domácnosť vyberie. Portál a aplikáciu do telefónu ešte len pripravujeme, server aplikácie je
už napísaný.

## Štyri vrstvy
| Vrstva | Kde je | Kto ju mení |
|---|---|---|
| **Jadro** | `/opt/redimo-domov` na počítači, `/opt/kardea` a `/opt/redimo-*` na strojoch | len vydanie Redimo Domov |
| **Domácnosť** | `/etc/kardea/domacnost/` | domácnosť: ľudia, izby, zariadenia, zapnuté moduly |
| **Doplnky** | `/opt/kardea/doplnky/`, vlastný Git domácnosti | agent domácnosti po schválení človekom; aktualizácia jadra ich neprepíše |
| **Stav** | databáza, Home Assistant, trezor | bežiaci systém |

Doplnok, ktorý sa osvedčí, bude môcť domácnosť ponúknuť Redimu cez kanál a po posúdení sa môže stať súčasťou jadra. Zatiaľ to
nejde, [podmienky pre prispievateľov](PRISPIEVANIE.md) sú len návrh.

## Stroje
[Serverová sústava](SERVERY.md) uvádza presné zostavy, spúšťanie, rozhrania a hranice rozšírenej prevádzky.

Na jednom počítači s Proxmox VE bežia tri oddelené stroje, jeden virtuálny a dva kontajnery:

| Meno | Druh | Obsah |
|---|---|---|
| `ha` | virtuálny stroj | Home Assistant OS a jeho doplnky |
| `mozog` | kontajner Debian 13 | databáza, pamäť, brána modelov, trezor, členovia, server aplikácie, Git domu, sieť domácností, domáca skupina, kanál a programy, ktoré nastavujú Home Assistant |
| `agenti` | kontajner Debian 13 | agent domácnosti s jej vlastným účtom, pracovná kópia doplnkov a skúšobňa cudzích riešení |

Na samotnom počítači je inštalátor `bin/domov` a časovače nočnej kontroly, aktualizácií a skúšobne.

Agent je oddelený zámerne. Nemá trezor ani prístup k bežiacej domácnosti. Stroj `agenti` je v domácej sieti ako iný počítač,
k domu sa nedostane, lebo nemá jeho heslá. Jeho kľúč na stroji `mozog` pozná len tri príkazy: podklady, návrh a stav. Zmenu odovzdá,
`mozog` ju skontroluje bez toho, aby z nej niečo spustil, človek ju schváli (`bin/domov schval`), nasadí ju krok `09-moduly` a dá sa
vrátiť.

Skúšobňa cudzích riešení je vypnutá, kým ju nezapne človek (`bin/domov skusobna zapni`). Cudzí kód v nej beží bez siete a len
vtedy, keď je doma pokoj.

## Moduly
`hlas` (základ), `svetla`, `hudba`, `budik`, `rano_vecer`, `kurenie`, `portal`, `pamat`, `kamery`, `tv`,
`zavlaha`, `agenti`, `kanal`, `odchod` (odchod a príchod), `dohlad` (upozornenia na vodu, mrazničku, batérie, okná),
`siet` (sieť domácností), `samokontrola` (či hlas funguje, čo je v neporiadku, čo dom urobil sám a koľko stojí AI),
`nakup` (nákupný zoznam), `casovac` (minútky), `spotrebice` (práčka, sušička, umývačka, vysávač), `vzduch` (vlhkosť, ventilátor,
čistička), `otazky` (odpovede na bežné otázky bez AI). Domácnosť si zapne, čo chce. Vypnutý modul nič nespúšťa a nič nevyžaduje.

Väčšina modulov je balík pre Home Assistant v `jadro/moduly/<modul>/` a nasadí ju krok `09-moduly`. Domácnosť môže modul upraviť
alebo pridať vlastný medzi doplnkami ([MODULY.md](MODULY.md)). `kanal` a `siet` balík nemajú, pripravia ich kroky `11-kanal` a
`14-siet`. `portal` zatiaľ nerobí nič.

## Čo funguje bez internetu
Ovládanie domu, rutiny, pamäť s pripomienkami a jednoduché hlasové povely s miestnym prepisom a hlasom. Voľný rozhovor potrebuje
internet a kľúč API domácnosti u poskytovateľa AI. Hlas odpovedí je zatiaľ vždy miestny.

## Ľudia a ich práva
Práva sú v reťazi podpísaných listín na stroji `mozog`, vynucuje ich Home Assistant ([CLENOVIA.md](CLENOVIA.md)). Zmenu potvrdí správca v aplikácii
Home Assistant, podpíše ju samostatný podpisovač kľúčom domu. Služba členov sa do Home Assistanta pripája sama, na `mozog` sa zvonka dostať netreba.

## Aplikácia v telefóne a na tablete
Hovorí len so serverom na stroji `mozog`, cez HTTPS a len v domácej sieti (`https://domov.local`). Certifikát podpisuje vlastná
autorita domácnosti, zariadenie sa prihlasuje vlastným kľúčom. Povel ide tou istou cestou ako hlas
([popis](../jadro/aplikacia/README.md), [zmluva](ROZHRANIE-APP.yaml)).

Server nasadí krok `15-aplikacia`. Beží pod vlastným používateľom a spojenie do internetu má zakázané. Vydanie
už nesie jej obrazovky, telefón a tablet sa k nim však ešte nevedia prihlásiť. Prihlásenie kľúčom zariadenia a balík pre Android
prinesie neskoršie vydanie. Zariadenia potom pridáva a odhlasuje človek príkazom `bin/domov aplikacia`.

## Pripojené služby
K domu sa dajú pripojiť ďalšie servery a služby v domácej sieti, napríklad televízna. Rozhranie je otvorené a opisuje ho
[SLUZBY.md](SLUZBY.md). Spojenie drží `mozog`: službu spozná podľa odtlačku kľúča, má pre ňu vlastný kľúč v trezore a povely jej posiela
len on. V Home Assistante má služba entity a skripty, povely idú cez strážcu a práva členov. O dome vie len to, čo jej dovolil správca.

## Trezor
Tajomstvá sú len v trezore domácnosti na stroji `mozog`, za behu v pamäti. Zadáva ich človek v konzole, inštalácia ich agentovi
neukáže. Agent s právami správcu počítača by sa k nim technicky dostal, preto si vyberte agenta, ktorému dôverujete, a po
inštalácii mu prístup odoberte. Obnovovací kód trezora si správca domácnosti pri inštalácii zobrazí a odloží mimo počítača. Redimo
ho nemá a nevie ho obnoviť.

## Git domu
Každý dom má na stroji `mozog` vlastný Git: vetvu `hlavna` z vydania a vetvu `domov` s doplnkami domácnosti. Pripraví ho krok
`16-git`, funguje bez internetu a bez účtu. Kópiu na GitHube, GitLabe, Codebergu alebo vlastnom serveri pripojí len človek
(`bin/domov git pripoj <adresa>`), prístup k nej leží v trezore. Čo od hostiteľa príde, je cudzí návrh: prejde kontrolou a nasadí sa
až po schválení. Podrobne v [SIET.md](SIET.md), kapitola Git domu a jeho ponuka.

## Kanál s Redimo ID
- Voliteľný a predvolene vypnutý. Domácnosť funguje rovnako aj bez neho. Ešte nie je v prevádzke, vydanie nemá kľúče Redima.
- Len odchádzajúce HTTPS spojenie z domácnosti. Zvonka sa do domácnosti nikto nepripája.
- Každá domácnosť má vlastný kľúč, správy sú podpísané.
- Smerom domov: odpovede podpory, poznatky, oznam o novej verzii.
- Smerom k Redimu: výsledok aktualizácie a ponuka doplnku. Otázky podpore, technický stav, skúsenosti a návrhy majú určený tvar,
  ale domácnosť ich zatiaľ nemá čím vytvoriť ([KANAL.md](KANAL.md)).
- Čo odchádza, prejde kontrolou osobných údajov a tajomstiev a schváli to človek domácnosti. Výsledok aktualizácie smie odísť sám,
  ak to človek raz povolí. Rozhovory, zvuk a obraz neodchádzajú nikdy.
- Čo príde, sú údaje. Účinok má len podpísané vydanie.
- Balík od domácnosti sa v Redime nespustí sám: karanténa, kontrola, posúdenie, skúška v izolácii, rozhodnutie.

## Sieť domácností
Domácnosti si majú vymieňať skúsenosti a riešenia, hodnotiť ich prínos a pracovať ďalej, aj keď centrála nejde. Spoločný je len
podpísaný denník a text doň pridá len človek, ktorý schválil jeho presné znenie. Popis je v [SIET.md](SIET.md).

- **Súhlas.** Program siete je súčasť produktu, spustí sa však až so súhlasom človeka, ktorý pri ňom vidí, čo odchádza a
  čo nikdy. Kedykoľvek ju vypne: `bin/domov modul vypni siet`.
- **Stav.** V tejto verzii ešte nebeží, vydanie nemá údaje centrály. Krok `14-siet` dovtedy prejde a nič nespustí. Dva skúšobné domy
  si 25. 12. 2026 vymenili zápisy aj s vypnutou centrálou. Druhé relé na inej linke ešte nie je.
- **Rada domácností.** Kým je centrála dostupná, rozhoduje Redimo. Keď dlhšie mlčí, denník uzatvára rada najlepšie hodnotených
  uzlov. Program člena rady je v každom dome siete a má tri oddelené časti: spojenie nemá podpisový kľúč, výpočet nemá internet
  ani kľúče a podpisovač nemá internet ani databázu. V dome, ktorý v rade ani vo výbore nie je, hneď skončí. Pomoc v rade sa dá
  odmietnuť aj samostatne: `bin/domov siet rada vypnut`.

## Domáca skupina
Domy jedného používateľa môžu tvoriť domácu skupinu. Ukazujú si stav a poplachy, strážia sa navzájom, držia si zašifrované zálohy
a ich agenti si delia opravy. Heslá, kľúče a obraz z kamier si nevymieňajú nikdy, budíky, kalendár, naučené vety a osobné veci
človeka zatiaľ tiež nie. Každú zmenu skupiny potvrdí správca v telefóne.

Služba skupiny je na stroji `mozog` samostatná a beží, len keď dom v skupine je. Potrebuje bežiacu sieť domácností, preto v tejto
verzii ešte nejde. Ovláda sa príkazmi `bin/domov skupina`, členov opisuje [CLENOVIA.md](CLENOVIA.md).

## Vydania
Vydanie má číslo verzie, podpis, súpis súborov s odtlačkami a zrozumiteľný zoznam zmien. Podpísané vydania budú až od verzie 1.0,
vývojová verzia podpis nemá a sama sa neaktualizuje.

Domácnosť vydanie overí, vyskúša nasucho, urobí snímku strojov, nasadí ho a skontroluje. Keď kontrola neprejde, vráti sa k
predošlej verzii a oznámi to. Redimo smie vydanie uvoľňovať postupne, najprv len časti domácností. Majiteľ si namiesto hlavnej
verzie môže zapnúť vetvu inej skupiny domácností (`bin/domov vetva`), tie Redimo neoveruje. Postup opisuje
[VYDAVANIE.md](VYDAVANIE.md).

## Inštalácia
Inštaláciu vedie `bin/domov` po krokoch. Každý krok vie sám overiť, či je hotový, a dá sa zopakovať. Agent aj
človek vidia rovnaký výsledok. Poradie krokov je v [NAVOD-AGENT.md](NAVOD-AGENT.md).
