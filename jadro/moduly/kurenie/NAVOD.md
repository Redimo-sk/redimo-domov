# Kúrenie

## Čo to robí
- V každej izbe s termostatom drží teplotu podľa času: ráno a večer keď ste doma, cez deň úspornú, v noci nočnú.
- Keď nikto nie je doma, drží úspornú teplotu. Cez dovolenku nižšiu z úspornej a nočnej. Po návrate platí zase plán.
- Časy, od ktorých sa uberá, znamenajú „najskôr od“. Kým ste večer hore, nočná teplota počká, kým dom neutíchne alebo kým
  nepoviete „dobrú noc“. Rovnako cez deň tá úsporná. Potom už platí, aj keď sa v noci niekto zobudí.
- Pred budíkom začne kúriť skôr.
- Keď je okno otvorené dlhšie než 2 minúty, v izbe nekúri. V zime to po pol hodine raz pripomenie.
- Spoločný kotol zapne, len keď je v niektorej izbe chladnejšie, než má byť. Hlasom sa kotol zapnúť ani vypnúť nedá.
- Pod 7 °C teplotu nikdy nenastaví.

Čo zmeníte na termostate alebo hlasom, platí do ďalšej zmeny plánu, napríklad do večera alebo do návratu domov.

## Čo povedať
„Je mi zima.“ „Je mi teplo.“ „V obývačke o stupeň viac.“ „Nastav v spálni dvadsať.“ „Koľko je v spálni stupňov?“
„Prečo sa nekúri?“ „Prečo je v kuchyni zima?“

## Čo nastaviť
| Čo | Na začiatku |
|---|---|
| Pracovný deň: ráno, deň, večer, noc od | 6:00, 8:00, 15:00, 22:00 |
| Víkend: ráno, deň, večer, noc od | 8:00, 15:00, 15:00, 22:00 |
| Začať kúriť pred budíkom | 60 minút, najviac 90 |
| Teplota v izbe: keď ste doma, úsporná, v noci | 21, 18 a 18 °C |

- Keď má deň a večer rovnaký čas, cez deň sa nešetrí. Na začiatku je to tak cez víkend.
- Teploty izieb sú v Home Assistante: Nastavenia, Zariadenia a služby, Pomocníci, „Teplota v spálni“ a podobne.
- Termostat aj snímač okna musia mať v Home Assistante oblasť svojej izby a snímač okna druh Okno.
- Vlastný časový program v hlavici vypnite, inak ho dom berie ako vašu ručnú zmenu.
- Najnižšiu a najvyššiu teplotu určuje profil domácnosti (`citlive.teplota`).
- Okno, ktoré smie ostať otvorené a nechcete o ňom počuť, patrí do `roly.json` ako `dom.nehlasit`. V izbe sa pri ňom
  aj tak nekúri.
- Kotol: povedzte svojmu agentovi, čím sa zapína, zapíše to do `roly.json` ako `kurenie.kotol`. Vlastnú ochranu kotla
  proti zamrznutiu nechajte zapnutú. Keď Home Assistant nebeží, kotol ostane tak, ako bol.

## Strop a mráz
- Pomocník „Prípustné prekročenie izbovej teploty“ začína na 0,5 °C. V `moduly/kurenie.json`
  môže mať izba vlastný limit, napríklad `{"tolerancia": {"kupelna": 2}}`.
- `kurenie.hlavny_teplomer` meria teplotu domu. Nad najvyššou žiadanou teplotou povoľuje
  `strop_beh` 1,5 °C pri kúrení a `strop_pokoj` 0,5 °C pri prestávke. Ak niektorá izba
  klesne pod `chlad_od` (16 °C), strop nebráni kúreniu podľa plánu.
- Po 58 minútach bez údajov pri teplote pod `mraz_od` (−5 °C) termostat drží rezervu
  `mraz_rezerva` (1 °C nad bežnými 15 °C), najviac po najnižšie želanie izieb.
  Ochrana skončí po oteplení o stupeň alebo po strate čerstvého vonkajšieho merania.
- Pri vypínači sú cykly vypnuté. Až po posúdení kúrenárom ich môže správca povoliť cez
  `bin/domov suhlas mraz_cykly ano`. Po 45 minútach prestávky môže kotol bežať 15 minút.
  Pri výpadku riadenia musí kotol bezpečne zastaviť vlastná poistka.

## Keď to nejde
- Opýtajte sa „Prečo sa nekúri v spálni?“ Dom povie skutočný dôvod.
- „Termostat neodpovedá“: vymeňte batériu a skúste, či ho vidno v Home Assistante.
- Izba sa neriadi: jej termostat je vypnutý alebo nemá oblasť. Vypnutý termostat dom sám nezapne, len pri mraze.
- Kotol ste prepli rukou: dom ho nechá tak do ďalšej zmeny plánu.

## Ako to vypnúť
`bin/domov modul vypni kurenie` a potom `bin/domov sprav 09-moduly`. Termostaty ostanú na poslednej teplote. **Kotol
ostane, ako bol, preto ho potom skontrolujte.** Poistka teploty a ochrana pred zamrznutím platia ďalej.
