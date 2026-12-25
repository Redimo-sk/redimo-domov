# Závlaha

## Čo to robí
- V zvolené dni a čas polieva záhradu, jeden okruh po druhom, každý tak dlho, ako mu nastavíte.
- Deň vynechá, keď za posledných 24 hodín pršalo, keď má pršať, keď je pod 5 °C alebo keď je pôda dosť vlhká. Zistí to,
  len keď má podľa čoho, pozri nižšie.
- Žiadny okruh netečie dlhšie než hodinu, ani keď vodu pustíte rukou. Po výpadku prúdu dom po naštartovaní zatvorí všetko, čo
  tečie. Keď sa Home Assistant vypína alebo reštartuje, vodu najprv zavrie. Prerušený okruh sa už nedolieva, ďalšie áno.
- Keď sa ventil nezatvorí, skúsi to trikrát, potom zatvorí hlavný ventil, ak ho má, a ozve sa aj v noci.
- V zimnom režime vodu nepustí ani na povel. Keď ju pustíte rukou, raz ju zatvorí a povie prečo. Keď ju pustíte znova,
  nechá ju tiecť, najviac hodinu.

## Čo povedať
„Zastav závlahu.“ „Kedy sa bude polievať?“ „Prečo sa dnes nepolievalo?“ „Zapni zimný režim závlahy.“

„Polej záhradu.“ „Polej záhradu desať minút.“ Toto funguje, len keď správca povolil `ventily` v časti `citlive` súboru
`domacnost.json`. Voda ani potom nepotečie hneď: do telefónu príde žiadosť, čo sa má poliať, a potvrdiť ju treba do minúty.
„Polej predný záhon.“ „Polievaj sad desať minút.“ poleje len ten okruh, keď ho dom pozná menom, pozri nižšie. Bez mena
poleje všetky zapnuté okruhy, každý zadaný počet minút, a na dážď sa nepozerá. Bez hlasu to isté urobí skript „Závlaha: pusti
vodu“ v Home Assistante.

„Zastav závlahu“ zatvorí všetky okruhy, aj tie pustené rukou, a nepotvrdzuje sa. „Zatvor vodu“ je iný povel, týka sa uzáveru
celého domu. Zimný režim sa vypína len v Home Assistante.

## Čo nastaviť
| Čo | Na začiatku |
|---|---|
| Čas, kedy sa začne polievať | päť hodín ráno |
| Dni v týždni | pondelok, streda, piatok |
| Zimný režim závlahy | vypnutý |
| Deň a mesiac (číslom), od ktorých sa zimný režim každý rok zapne sám | 1 a 11, teda 1. november |
| Vlhkosť pôdy, od ktorej sa nepolieva; len so snímačom | 50 % |
| Pri každom okruhu názov, dĺžka 1 až 60 minút a zapnutie | 10 minút, vypnutý |

**Kým nezapnete aspoň jeden okruh, nič sa nepolieva.** Na jar zimný režim vypnite, sám sa nevypne. Do ďalšej zimy sa potom
sám nezapne. Keď závlahu pridáte v zime, zimný režim sa do dvoch minút zapne sám.

Tieto veci povedzte svojmu agentovi, zapíše ich do `roly.json` v profile domácnosti a spustí kroky `08-hlas` a `09-moduly`:

| Rola | Čo doň patrí |
|---|---|
| `zavlaha.okruhy` | ventily alebo vypínače okruhov v poradí, v akom sa má polievať; povinné |
| `zavlaha.hlavny` | hlavný ventil, ktorý sa zatvorí pri poruche |
| `zavlaha.dazd` | dažďový snímač |
| `zavlaha.pocasie` | počasie: dážď, predpoveď a teplota; bez neho závlaha teplotu nepozná a mráz nestráži |
| `zavlaha.vlhkost_pody` | snímače vlhkosti pôdy v percentách |

Mená, ktorými okruhy voláte, zapíše agent do `moduly/zavlaha.json` presne v tvare, v akom ich hovoríte. Dom ich sám neskloňuje:
`{"okruhy": [{"entita": "valve.predny_zahon", "tvary": ["predný záhon"]}, {"entita": "valve.sad", "tvary": ["sad"]}]}`

- Nový okruh pridajte na koniec zoznamu. Nastavenia patria k poradiu, inak by sa pomiešali.
- Na stránke Domov je prvých dvanásť okruhov, ďalšie nastavíte v Home Assistante.
- Ventil musí hlásiť, či je otvorený. Keď hlási „zatvorený“ a voda pritom tečie, dom to nezistí.
- Pri výpadku prúdu alebo páde Home Assistanta vodu nemá kto zatvoriť, kým znova nenabehne. Ak má ventil vlastný časový
  limit, nastavte ho tiež.

## Keď to nejde
- **Nepolievalo sa:** opýtajte sa „Prečo sa dnes nepolievalo?“. Skontrolujte, či je zapnutý okruh aj dnešný deň.
- **Dom hlási, že sa ventil nezatvoril:** zatvorte prívod vody rukou a ventil skontrolujte. Kým nehlási „zatvorený“,
  závlaha nepolieva.
- **Hlavný ventil je zatvorený:** otvorte ho sami, keď je porucha odstránená. Závlaha ho nikdy neotvára.
- **Okruh sa neozýva:** pozrite batériu, prúd a dosah. Závlaha ho vynechá a poleje ostatné.
- **Bol výpadok prúdu:** začiatok dobehne, keď nemešká viac než dve hodiny. Inak počká na ďalší nastavený deň.
- **Zatvorili ste okruh rukou a začal ďalší:** celé polievanie ukončí „Zastav závlahu“.

## Ako to vypnúť
Najprv povedzte „Zastav závlahu“ a skontrolujte, že voda netečie. Potom `bin/domov modul vypni zavlaha` a
`bin/domov sprav 09-moduly`. Vypnutý modul už vodu nestráži a jeho nastavenia sa zmažú.
