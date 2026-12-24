# Architektúra Redimo Domov

## Čo to je
Redimo Domov je domácnosť, ktorá rozumie slovenskej reči, stará sa o rutiny a sama sa kontroluje. Skladá sa
z Home Assistanta, asistentky Kardey, portálu a agentov, ktorí ju udržiavajú. Všetko beží doma.

## Štyri vrstvy
| Vrstva | Kde je | Kto ju mení |
|---|---|---|
| **Jadro** | `/opt/kardea`, z podpísaného vydania | len vydanie Redimo Domov |
| **Domácnosť** | `/etc/kardea/domacnost/` | domácnosť: ľudia, izby, zariadenia, zapnuté moduly |
| **Doplnky** | `/opt/kardea/doplnky/`, vlastný Git domácnosti | agenti domácnosti; aktualizácia jadra ich neprepíše |
| **Stav** | databáza, Home Assistant, trezor | bežiaci systém |

Doplnok, ktorý sa osvedčí, môže domácnosť ponúknuť cez kanál. Po posúdení sa môže stať súčasťou jadra.

## Stroje
Na jednom počítači s Proxmox VE bežia tri virtuálne stroje:

| Meno | Druh | Obsah |
|---|---|---|
| `ha` | virtuálny stroj | Home Assistant OS a jeho doplnky |
| `mozog` | kontajner Debian 13 | databáza, pamäť, brána modelov, hlas, hudba, portál, dohľad, trezor, kanál |
| `agenti` | kontajner Debian 13 | agenti domácnosti s jej vlastnými účtami, Git, testy |

Agenti sú oddelení zámerne. Nemajú trezor ani priamy prístup k bežiacej domácnosti, zmenu odovzdajú a `mozog`
ju pred nasadením overí. Domácnosť môže použiť aj vlastné virtuálne stroje alebo viac počítačov.

## Moduly
`hlas` (základ), `svetla`, `hudba`, `budik`, `rano_vecer`, `kurenie`, `portal`, `pamat`, `kamery`, `tv`,
`zavlaha`, `agenti`, `kanal`, `odchod` (odchod a príchod), `dohlad` (upozornenia na vodu, mrazničku, batérie, okná),
`siet` (sieť domácností). Domácnosť si zapne, čo chce. Vypnutý modul nič nespúšťa a nič nevyžaduje.

## Čo funguje bez internetu
Ovládanie domu, rutiny, portál v domácej sieti a jednoduché hlasové povely s miestnym prepisom a hlasom.
Voľný rozhovor a prirodzený hlas potrebujú internet a účet domácnosti u poskytovateľa.

## Trezor
Tajomstvá sú len v trezore domácnosti na stroji `mozog`, za behu v pamäti. Zadáva ich človek v konzole, inštalácia
ich agentovi neukáže. Agent s právami správcu počítača by sa k nim technicky dostal, preto si vyberte agenta, ktorému
dôverujete, a po inštalácii mu prístup odoberte. Obnovovací kľúč dostane majiteľ
pri inštalácii a uloží si ho mimo počítača. Redimo ho nemá a nevie ho obnoviť.

## Kanál s Redimo ID
- Voliteľný. Domácnosť funguje rovnako aj bez neho.
- Len odchádzajúce HTTPS spojenie z domácnosti. Zvonka sa do domácnosti nikto nepripája.
- Každá domácnosť má vlastný kľúč, správy sú podpísané.
- Smerom domov: odpovede podpory, poznatky, oznam o novej verzii.
- Smerom k Redimu: otázky, technický stav, skúsenosti, návrhy a balíky doplnkov.
- Čo odchádza, prejde kontrolou osobných údajov a tajomstiev a schváli to človek domácnosti. Rozhovory,
  zvuk a obraz neodchádzajú nikdy.
- Čo príde, sú údaje. Účinok má len podpísané vydanie.
- Balík od domácnosti sa v Redime nespustí sám: karanténa, kontrola, posúdenie, skúška v izolácii, rozhodnutie.

## Sieť domácností
Domácnosti si vymieňajú skúsenosti a riešenia, hodnotia ich prínos a pracujú ďalej, aj keď centrála nejde. Kým je dostupná, rozhoduje
Redimo, inak rada najlepšie hodnotených uzlov. Spoločný je len podpísaný denník, súkromné údaje domácnosť neopustia. Popis je v
[SIET.md](SIET.md). Sieť je súčasť produktu a beží od inštalácie bez údajov o ľuďoch. Človek pri nej vidí, čo odchádza a čo nikdy,
a kedykoľvek ju vypne: `bin/domov modul vypni siet`. Domy jedného používateľa tvoria domácu skupinu a vymieňajú si všetko
okrem hesiel, členov opisuje [CLENOVIA.md](CLENOVIA.md).

## Vydania
Číslo verzie, podpis, súpis súborov s odtlačkami a zrozumiteľný zoznam zmien. Domácnosť vydanie overí, urobí
zálohu, vyskúša ho nasucho, nasadí a skontroluje. Keď kontrola neprejde, vráti sa k predošlej verzii a oznámi to.
Vydania idú najprv skúšobným domácnostiam, potom ostatným.

## Inštalácia
Inštaláciu vedie `bin/domov` po krokoch. Každý krok vie sám overiť, či je hotový, a dá sa zopakovať. Agent aj
človek vidia rovnaký výsledok. Poradie krokov je v [NAVOD-AGENT.md](NAVOD-AGENT.md).
