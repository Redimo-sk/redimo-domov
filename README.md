# Redimo Domov

Domácnosť, ktorá rozumie slovenčine. Spája Home Assistant, hlasovú asistentku Kardeu a agentov AI, ktorí ju pomáhajú postaviť
a udržiavať. Má bežať u vás doma na jednom bežnom počítači.

**Rozhodujete vy.** Zmeny, ktoré agenti pripravia, sa majú nasadiť až po vašom schválení. Samotný hlasový povel neotvorí dvere ani bránu
a nevypne alarm, takú žiadosť musí potvrdiť človek.

> **Vývojová verzia. Zatiaľ si ju, prosíme, len pozrite, neinštalujte ju.**
> Jednotlivé časti skúšame zvlášť, celú inštaláciu na čistom počítači sme ešte nevyskúšali. Návod sa začína vymazaním celého disku,
> preto ho nikdy neskúšajte na počítači, na ktorom máte svoje údaje. Keď bude verzia pripravená na používanie, napíšeme to sem.

## Čo má vedieť
- **Rozumieť po slovensky.** Jednoduché povely aj bez internetu, hlasom vtedy menej presne. Na voľný rozhovor treba vlastný účet
  AI, zvyčajne platený.
- **Postarať sa o každodenné veci.** Svetlá, budík, kúrenie, ráno a večer, odchod z domu, upozornenia na vodu, mrazničku či
  otvorené okno.
- **Fungovať samostatne.** Na bežnú prevádzku nepotrebuje naše servery ani iné domácnosti.
- **Aktualizovať sa sama.** Aktualizácie si môžete odložiť alebo vypnúť.
- **Zlepšovať sa s ostatnými.** Domácnosti si budú môcť vymieňať vylepšenia, nie údaje o ľuďoch.

## Čo je hotové
| Časť | Stav |
|---|---|
| Inštalátor po krokoch, trezor na heslá, profil domácnosti | napísané, väčšina krokov vyskúšaná jednotlivo |
| Slovenské povely, hlásenia, svetlá, budík, kúrenie, ráno a večer, odchod, dohľad | vyskúšané v skúšobnom Home Assistante |
| Potvrdzovanie dverí, brány a alarmu | vyskúšané v skúšobnom Home Assistante, na skutočnom telefóne ešte nie |
| Zálohy a samočinné aktualizácie | napísané, čakajú na skúšku na čistom počítači |
| Podpora cez Redimo ID a sieť domácností | napísané, ešte nebežia |
| Pamäť asistentky, agenti domácnosti, televízor, hudba, závlaha, kamery | dokončujeme, v tomto repozitári ešte nie sú |
| Portál a aplikácia do telefónu | pripravujeme |

## Čo si pozrieť
| Chcem | Dokument |
|---|---|
| rozumieť, ako je to postavené | [docs/ARCHITEKTURA.md](docs/ARCHITEKTURA.md) |
| vedieť, aký počítač a účty bude treba | [docs/POZIADAVKY.md](docs/POZIADAVKY.md) |
| vidieť, ako domácnosť postaví agent AI | [PROMPT.md](PROMPT.md) a [docs/NAVOD-AGENT.md](docs/NAVOD-AGENT.md) |
| vedieť, čo pri tom urobí človek | [docs/NAVOD-CLOVEK.md](docs/NAVOD-CLOVEK.md) |
| poznať sieť domácností | [docs/SIET.md](docs/SIET.md) |

Dokumenty opisujú, ako má Redimo Domov fungovať. Viaceré sú návrhy a do verzie 1.0 sa môžu zmeniť.

## Súkromie
- Vaša domácnosť neposiela Redimu rozhovory, zvuk ani obraz.
- Ak si pripojíte účet AI, hlas a text rozhovoru spracúva jeho poskytovateľ podľa svojich podmienok.
- Agent AI, ktorý dom stavia, má počas práce prístup k počítaču. Čo pritom číta, spracúva jeho poskytovateľ. Po inštalácii mu
  prístup odoberiete.
- Podpora je na začiatku vypnutá. Keď si ju zapnete, Redimo dostane vašu otázku, číslo verzie, dotknutú časť, čo ste už skúsili, záznam
  o chybe bez osobných údajov a internetovú adresu, z ktorej sa pripájate. Každú otázku pred odoslaním vidíte a schválite. Technický
  stav domácnosti odchádza sám, len ak to raz povolíte.
- Sieť domácností sa zapne, len keď s ňou pri inštalácii súhlasíte, a vypnúť ju môžete kedykoľvek. Ostatným domácnostiam v sieti
  potom samy odchádzajú technické správy bez voľného textu. Texty najprv 24 hodín čakajú, kde si ich môžete pozrieť a zastaviť. Potom
  odídu samy, skôr len s vaším súhlasom.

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

**English:** Redimo Domov is a smart home that understands Slovak, built on Home Assistant. This is a development version: please have a
look, but do not install it yet. The installation guide starts by erasing the whole disk.
