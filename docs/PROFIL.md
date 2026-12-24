# Profil domácnosti

Profil je priečinok so štyrmi JSON súbormi. Jadro (`jadro/kardea/`) číta údaje
len odtiaľto – rovnaký kód beží v každej domácnosti. Prednastavená cesta je
`/etc/kardea/domacnost/`, premenná prostredia `KARDEA_DOMACNOST` ju prepíše.
Vzorová (vymyslená) domácnosť je v `domacnost-vzor/`.

## Súbory

| Súbor | Obsah |
|---|---|
| `domacnost.json` | identita domácnosti, asistentka, osoby, zapnuté moduly |
| `stroje.json` | adresy a porty strojov (`ha`, `mozog`, `agenti`, ďalšie voľné) |
| `miestnosti.json` | zoznam miestností a ich prepojenie na oblasti v Home Assistant |
| `roly.json` | vlastné pomenovania entít (kľúč → entity_id alebo zoznam) |

## Polia `domacnost.json`

| Pole | Pravidlo |
|---|---|
| `verzia` | musí byť `1` |
| `id` | `^[a-z0-9][a-z0-9-]{2,31}$` |
| `nazov`, `casove_pasmo` | neprázdny reťazec, napr. `Europe/Bratislava` |
| `jazyk` | len `"sk"` |
| `asistentka` | `meno`, `budiace_slovo`, `oslovovanie`: `vykanie`/`tykanie` |
| `osoby` | zoznam: `id` (`^[a-z0-9_]{2,24}$`), `meno`, `oslovenie`, `rola` (`vlastnik`/`dospely`/`dieta`/`host`), `pritomnost` (entity_id alebo `null`); aspoň jeden `vlastnik`; id bez duplicít |
| `moduly` | meno známeho modulu → `true`/`false`; známe: hlas, svetla, hudba, budik, rano_vecer, kurenie, portal, pamat, kamery, tv, zavlaha, agenti, kanal, odchod (odchod a príchod), dohlad (upozornenia na vodu, mrazničku, batérie, okná), siet (sieť domácností, v návrhu zapnutá) |
| `miesta` | nepovinné; zoznam `{ id, nazov, kde, opis }`: domov a ďalšie miesta, o ktorých sa hovorí, napríklad chata; `opis` je jedna veta alebo `null` |
| `citlive` | nepovinné; o čo smie hlas a AI požiadať, kto to potvrdí a v akých hraniciach je teplota, pozri nižšie |

### Citlivé zariadenia (`citlive`)

Zlý prepis alebo cudzí hlas za dverami nesmie odomknúť dom, otvoriť garáž ani vypnúť alarm. Hlas a AI preto citlivé
zariadenia nikdy neovládajú priamo. Hodnota `true` znamená len to, že o ne smú **požiadať**.

- **Potvrdí človek:** odomknúť, otvoriť bránu, garáž či vodu, vypnúť alarm, zapnúť bojler, kotol či saunu. Žiadosť príde
  do telefónu oprávnenej osoby, platí raz a najviac 60 sekúnd. Vypnúť sa to nedá.
- **Stačí povedať:** zamknúť, zapnúť alarm, zatvoriť vodu alebo plyn, vypnúť ohrev. Bránu len vtedy, keď je v
  `brany_s_ochranou`.
- **Nikdy:** otvoriť plyn. Zariadenie, ktoré si pýta kód, treba obslúžiť na ňom, kód sa nikde neukladá.

| Pole | Čo doň patrí | Keď chýba |
|---|---|---|
| `zamky` | smie hlas požiadať o zámky | `false` |
| `brany` | garážové a vjazdové brány, dvere na motor a ich tlačidlá | `false` |
| `alarm` | alarm a siréna | `false` |
| `kamery` | kamery; žiadosti pre ne zatiaľ nie sú, preto povolenie nič nemení | `false` |
| `ventily` | uzávery vody a plynu | `false` |
| `ohrev` | bojlery, kotly, sauny a každé kúrenie, ktoré nestráži poistka teploty | `false` |
| `brany_s_ochranou` | zoznam entít `cover.…`: motorové brány, ktoré sa pred prekážkou samy zastavia; len tie smie hlas zatvoriť | `[]`, žiadna |
| `potvrdzuju` | zoznam `id` osôb, ktoré okrem vlastníkov smú žiadosť potvrdiť v telefóne | `[]`, len vlastníci |
| `zariadenia` | čo ovláda zariadenie, z ktorého mena to nevidno: `{"switch.kanal_1": "ohrev", "switch.kanal_2": "bezne"}`; druh z tejto tabuľky (`zamky` až `ohrev`) alebo `bezne` | `{}`, platí odhad podľa mena |
| `teplota` | `najmenej` a `najviac`: celé čísla 5 až 30 °C, `najmenej` je nižšie; `mraz`: `true`/`false`, ochrana pred zamrznutím | `7`, `26` a `true` |

Hranice `teplota` platia len pre izbové kúrenie a klimatizáciu: pre zariadenie, ktorému sa dá nastaviť najviac
25 až 35 °C, v dome so stupňami Celzia. Kotla, bojlera, sauny ani chladničky sa poistka teploty nikdy nedotkne.
Kúrenie s iným alebo neznámym najvyšším nastavením preto patrí medzi `ohrev` a hlasu sa neponúkne. Patrí tam aj kúrenie
s menom kotla, bojlera či sauny; izba „Kotolňa“ nie.

`zariadenia` hovorí, čo je na vypínači, z ktorého mena to nevidno, v Home Assistante aj na stroji `mozog`. Citlivosť len pridáva:
hodnota `bezne` znamená „nič citlivé na ňom nie je“, ale zariadenie s menom, typom alebo obsahom brány, zámku, alarmu či kotla
hlasu neodkryje. Keď sa volá ako brána a brána to nie je, premenujte ho v Home Assistante. Zámky, alarmy, sirény, kamery,
uzávery a ohrievače vody (`lock`, `alarm_control_panel`, `siren`, `camera`, `valve`, `water_heater`) sem nepatria, citlivé sú vždy.

Termostat, ktorý zapína kotol, izbové kúrenie nie je, hoci sa dá nastaviť najviac 35 °C: spoločný kotol sa cez neho
spúšťa práve vysokou teplotou. Uveďte ho v `roly.json` v role `kurenie.kotol`. Poistky teploty vynechajú túto rolu aj
každé zariadenie s menom kotla, bojlera alebo sauny (kotolňa je miestnosť, tá sa ráta ako izba). Zároveň patrí medzi `ohrev`,
takže ho hlas ani AI sami nezapnú.

### Ochrana pred zamrznutím

Keď v miestnosti nameria izbové kúrenie menej než 7 °C a nekúri (je vypnuté, chladí, alebo má cieľ pod 7 °C), dom ho
zapne na 7 °C, a keď je `najmenej` vyššie, na `najmenej`. Kontroluje to raz za 5 minút a ten istý termostat dostane povel
najviac raz za 30 minút. Správu o tom, kde, koľko nameralo a čo urobil, pošle do telefónov, o tej istej miestnosti
najviac raz za deň. Kde kúrenie zapnúť nevie, len upozorní.

Vypnúť ju smie len človek v profile: `"teplota": {"mraz": false}`. Je to pre dom s vypustenou vodou, napríklad chatu
odstavenú na zimu, kde nemá čo zamrznúť a kúrenie by len míňalo. Po zmene spustite krok `09-moduly`. V Home Assistante
prepínač nemá a hlas ani AI ju vypnúť nesmú.

**Na čo sa nedá spoľahnúť:**

- Funguje, len keď beží Home Assistant, kúrenie je dostupné a má z čoho kúriť (elektrina, plyn, batéria v hlavici).
  Nenahrádza protimrazovú ochranu kotla. Keď je kúrenie zapnuté a miestnosť sa aj tak ochladí pod 7 °C, len upozorní, že
  treba skontrolovať kotol a hlavicu.
- Chráni len miestnosti, kde teplotu meria samo izbové kúrenie. Samostatné snímače teploty nesleduje.
- Teplota, ktorú zariadenie neohlásilo viac než 24 hodín, je neznáma. Dom sa o ňu neopiera a raz za týždeň povie, ktorá
  hlavica sa neozýva. Po reštarte Home Assistanta sa stará hodnota môže deň tváriť ako čerstvá.
- Niektoré hlavice s vybitou batériou hlásia ďalej poslednú teplotu. Keď sa týždeň ani raz nezmení, dom na to upozorní, ale
  chráni podľa nej ďalej.

Kto môže potvrdiť: osoba potrebuje v Home Assistante vlastný účet, ten má byť priradený jej osobe (Nastavenia, Ľudia) a
rovnakým účtom má byť prihlásená aplikácia v telefóne. `pritomnost` v profile musí byť táto osoba (`person.…`) alebo
zariadenie, podľa ktorého sa sleduje. Bez telefónu sa dá potvrdiť tlačidlom vnútri z roly `potvrdenie.tlacidlo` (`event`
alebo `binary_sensor`) v miestnosti, kde má dom čím hovoriť. Tlačidlo musí patriť skutočnému prístroju: vypočítané
(šablóna, skupina, prah) ani softvérové nepotvrdí nič a dom to povie v Opravách aj v `bin/domov over 08-hlas`. Keď nemôže
potvrdiť nikto, žiadosť sa neprijme.

Strážia to dve vrstvy. V Home Assistante beží strážca (integrácia `redimo_domov`), ktorý pri každom povele hlasu a AI znova
zistí, či je zariadenie citlivé. Keď po aktualizácii Home Assistanta prestane platiť, stiahne citlivé z ponuky a povie to
v Opravách aj v `bin/domov over 08-hlas`. Druhou vrstvou je stroj `mozog`, ktorý ponuku kontroluje zvonka. Nastavenie
strážcu vzniká z profilu; po jeho zmene spustite krok `08-hlas`, Home Assistant sa pri tom reštartuje. Vlastné automatizácie
so spúšťačom Veta, ktoré citlivé zariadenie ovládajú samy, Redimo Domov nemení, ale upozorní na ne.

Keď vaša automatizácia na zmenu zariadenia odomyká, otvára, vypína alarm alebo zapína ohrev, strážca hlasu nedá ani to
zariadenie, ktoré ju spúšťa, napríklad `input_button.prichod`. Zamknúť, zavrieť, zapnúť alarm a vypnúť ohrev je v poriadku.
Keď do automatizácie nevidí (príkaz, udalosť, šablóna), zoberie hlasu len pomocníka a tlačidlo, nie svetlo. Vymenuje ich
`bin/domov over 08-hlas`.

Krok `08-hlas` stiahne citlivé zariadenia z ponuky pre hlas, aj tie povolené. Rovnako scény, skupiny a skripty, ktoré ich
ovládajú alebo na ne ukazujú názvom. Pri skripte číta, čo naozaj robí, aj cez ďalšie skripty a predlohy, a pri
každom stiahnutom povie dôvod. Skript, ktorý vyberá zariadenie šablónou, spúšťa príkaz mimo Home Assistanta alebo
sa nedá prečítať, je neistý a hlas ho nedostane. Výnimkou sú skripty zapnutých modulov, ktoré na to modul určil: tie
overilo vydanie a strážca ich pustí, len kým sa ich obsah v Home Assistante nezmení. To isté platí pre automatizácie, hlas by vedel vypnúť aj tú, ktorá
stráži vodu. Čo program nevie určite zaradiť, berie ako citlivé a vypíše to.
Platí to aj neskôr: keď skriptu pribudne brána alebo zariadenie premenujete na „Brána“, do 10 minút ho hlasu zoberieme
a povieme to.

Nové zariadenia kontroluje stroj `mozog` aspoň každých 10 minút. Bezpečné z druhov, ktoré Home Assistant ponúka
predvolene (svetlá, rolety, izbové kúrenie, snímače teploty), ponúkne hlasu sám. O citlivých a neistých raz povie
upozornením v Home Assistante a nechá ich vypnuté. Čo človek hlasu vypol, znova sám neponúkne. Zoznam má v
`/var/lib/kardea/ponuka.json`.

Vypínač alebo tlačidlo, pri ktorom ani meno, ani svetlo na tom istom zariadení, ani profil nehovoria, čo ovláda, hlasu sám
neponúkne a raz sa naň opýta. Keď ho v `zariadenia` označíte ako `bezne` alebo mu dáte jasné meno, napríklad „Lampa“, do
10 minút ho ponúkne. Neznámy vypínač, ktorý už v ponuke je, z nej nesťahuje, ale povie o ňom.

Rozhovor s Kardeou má mať na ovládanie vybraný len Assist. Iné rozhranie ponuku pre hlas obchádza, `bin/domov over
08-hlas` to povie ako chybu a rozhodnutie nechá na človeka.

### Budiace slovo

`asistentka.budiace_slovo` má zodpovedať tomu, na čo hlasové jednotky naozaj počúvajú, napríklad `Okay Nabu`. Toto
slovo dom uvádza ľuďom v doklade o odovzdaní. Program budiace slovo na jednotke nemení, lebo vlastné „Hej Kardea“
zatiaľ nemáme. Kontrola (`bin/domov over 09-moduly`) vypíše, čo má každá jednotka zapnuté a čo ponúka, a nesúlad s
profilom ukáže ako chybu. Veľké písmená, diakritika ani čiarky nerozhodujú.

## Ostatné súbory

- `stroje.json`: každý stroj `{ "adresa": IPv4/IPv6/meno hostiteľa, "port": 1–65535 }`.
- `miestnosti.json`: `{ id, nazov, kde, kam, oblast_ha, satelit, reproduktor, hlasenia }`; `satelit`/`reproduktor` sú entity_id alebo `null`; id a `oblast_ha` bez duplicít.
- `roly.json`: rola `dom.nehlasit` je zoznam vecí, ktoré smú ostať otvorené alebo zapnuté a domácnosť o nich nechce
  počuť. Staršie `dohlad.nestrazit`, `odchod.nehlasit` a `rano_vecer.nevsimat` sa do nej pri čítaní zlúčia samy.
- `roly.json`: kľúč v tvare `oblast.meno` (`^[a-z_]+(\.[a-z0-9_]+)+$`) → entity_id alebo neprázdny zoznam entity_id. Entity_id: `^[a-z][a-z0-9_]*\.[a-z0-9_]+$`.

- `moduly/<id>.json`: nepovinné vlastné údaje modulu, napríklad obľúbené stanice modulu `hudba`. Je to jeden JSON
  objekt, jeho polia opisuje `NAVOD.md` modulu a kontroluje ich modul. Návrh profilu ani jeho prijatie tieto súbory
  nemení.

Chýbajúci súbor, neznáme pole, duplicitné id a neplatná hodnota sú chyba –
nikdy nie tichá predvolená hodnota. Výnimkou sú nepovinné polia: `citlive`
má predvolené tie najopatrnejšie hodnoty a chýbajúce `miesta` znamenajú prázdny zoznam. Načítané objekty sú nemenné (frozen
dataclass, tuple, MappingProxyType).

## Použitie v kóde

```python
from kardea_domacnost import nacitaj, ChybaProfilu

d = nacitaj()                      # cesta z KARDEA_DOMACNOST alebo /etc/kardea/domacnost
d = nacitaj("/cesta/k/profilu")
d.osoba("jana").meno               # Osoba alebo None
d.vlastnici()                      # tuple vlastníkov
d.miestnost_podla_oblasti("vzor_obyvacka")
d.rola("termostat.hlavny")         # "climate.vzor_termostat_hlavny"
d.roly_zoznam("dvere.vchod")        # tuple všetkých entít
d.modul("hlas")                    # True; neznámy modul = ChybaProfilu
d.udaje("hudba")                   # údaje z moduly/hudba.json, len na čítanie; {} keď súbor nie je
d.miesto("domov").kde              # "doma"; None, keď miesto nie je
d.citlive_povolene("zamky")        # False; smie hlas požiadať? neznámy druh = ChybaProfilu
d.brany_s_ochranou                 # tuple entít cover.…
d.zariadenia                       # entita → druh alebo "bezne", len na čítanie
d.potvrdzovatelia()                # vlastníci a osoby z citlive.potvrdzuju
d.teplota_hranice()                # (7, 26)
d.mraz                             # True, ochrana pred zamrznutím
d.adresa("ha")                     # "192.0.2.10"
d.url("ha", cesta="api")           # "http://192.0.2.10:80/api"
```

## Ako profil overiť

```bash
python3 -I jadro/kardea/bin/kardea_domacnost.py over domacnost-vzor
```

Návratový kód `0` = v poriadku, `1` = každá chyba vypísaná po riadku so súborom,
poľom, problémom a radou, čo s tým. Testy: `python3 -m pytest -q testy/test_kardea_domacnost.py`.
