# Vydania a aktualizácie

Stav: návrh 0.1 z 23. 12. 2026. Nástroje sa pripravujú.

## Číslo verzie
`ROK.MESIAC.PORADIE`, napríklad `2027.2.0`. Vývojové zostavy majú na konci `-vyvoj` a do domácností nejdú.

## Čo obsahuje vydanie
| Súbor | Obsah |
|---|---|
| `redimo-domov-<verzia>.tar.gz` | celý strom vydania, len obyčajné súbory bez odkazov |
| `SUPIS.json` | verzia, najstaršia verzia, z ktorej sa dá prejsť, odtlačok SHA-256 každého súboru, zmeny databázy a Home Assistanta, závažnosť, dotknuté moduly |
| `SUPIS.sig` | podpis súpisu kľúčom Ed25519 |
| `ZMENY.md` | čo sa zmení pre ľudí, jednou až tromi vetami na položku |

Verejné kľúče Redima sú v každom vydaní dva: používaný a záložný. Nový kľúč ohlási vydanie podpísané starým.
Podpis overí `openssl`, ktorý je na každom stroji.

## Zoznam vydaní
Domácnosť číta jediný súbor `vydania.json` a jeho podpis `vydania.sig`. Je verejný, bez prihlásenia, a jeho adresa sa
dá zmeniť v nastavení domácnosti.
```json
{"format": 1, "poradie": 12, "vydane": "2027-02-05T18:00:00Z", "plati_do": "2027-03-07T18:00:00Z",
 "vydania": [{"verzia": "2027.2.0", "zavaznost": "bezna", "najstarsia": "2027.1.0", "kanal": "stabilne", "podiel": 10,
   "zmeny": ["Kardea rozumie ďalším vetám o kúrení."], "cesta": "2027.2.0/", "velkost": 1834000,
   "odtlacok_supisu": "<SHA-256 súboru SUPIS.json>"}]}
```
- Podpis je rovnaký ako pri súpise: Ed25519 nad presnými bajtmi súboru.
- `poradie` len rastie. Domácnosť starší zoznam, než už videla, odmietne.
- Po `plati_do` domácnosť zoznam nepoužije a povie človeku, že sa nevie dostať k aktuálnemu. Redimo zoznam obnovuje
  aspoň raz za dva týždne, aj keď nové vydanie nie je.
- `podiel` je percento domácností, ktoré už smú vydanie nasadiť. Domácnosť si raz vyberie náhodné číslo 0 až 99,
  drží ho u seba a neposiela ho. Bezpečnostné vydanie má vždy podiel 100.

## Dva druhy vydaní a dva vypínače
| Druh | Čo obsahuje | Predvolene |
|---|---|---|
| bezpečnostné | len opravy bezpečnostných chýb, žiadne nové funkcie | inštaluje sa samo, najneskôr do 24 hodín |
| funkčné | nové funkcie a bežné opravy | inštaluje sa samo, upozornenie deň vopred |

Domácnosť môže každý druh zvlášť vypnúť alebo odložiť, jednoducho a bez udania dôvodu. Kto vypne funkčné vydania,
dostáva bezpečnostné opravy ďalej. Bezpečnostné opravy sú vždy zadarmo a povedia, čo opravili a či treba niečo urobiť.

**Nikdy samo, vždy s osobitným súhlasom domácnosti:** nový tok údajov von, nový poskytovateľ AI, zapnutie kamier,
mikrofónov, zámkov alebo rozpoznávania osôb, zmena ceny alebo podmienok. Vydanie smie takú funkciu priniesť, ale
vypnutú. Zmenu, ktorá niečo citeľne zhorší alebo odoberie, Redimo oznámi vopred a doterajšia verzia ostane použiteľná.

## Podmienky vydania v Redime
1. Kontrola údajov: žiadny údaj skutočnej domácnosti ani tajomstvo, ani v histórii.
2. Cielené testy zmenených častí a posúdenie agentom inej modelovej rodiny.
3. Inštalácia alebo prechod na čistom stroji.
4. Podpis až po schválení. Podpisový kľúč je v trezore Redima a vydávací nástroj ho nikdy nevypíše.
5. Bezpečnostná oprava vychádza oddelene od nových funkcií, ak sa to technicky dá.
6. `ZMENY.md` vymenuje každý nový tok údajov, poskytovateľa AI a citlivú funkciu. Bez toho sa vydanie nezostaví.
7. Vydané bezpečnostné opravy ostanú na stiahnutie najmenej desať rokov alebo do konca podpory, podľa toho, čo je
   dlhšie.

## Uvoľňovanie
`skusobne` → najmenej tri dni bez zlyhania → `stabilne` po častiach: desatina domácností, polovica, všetky.
Keď pribúdajú zlyhania, uvoľňovanie sa zastaví samo.

## Čo urobí domácnosť
1. Dozvie sa o vydaní z kanála, alebo si raz denne pozrie zoznam vydaní.
2. Stiahne ho a overí podpis, odtlačky a či naň môže prejsť. Pri chybe skončí a nič nezmení. Zapnúť sa dá len
   overená a novšia verzia. Návrat je možný len na verziu, ktorá bežala tesne predtým.
3. Upozorní človeka, čo sa zmení a kedy. Nasadí ju sama, na súhlas nečaká. Človek môže vydanie odložiť alebo daný
   druh vypnúť.
4. Urobí zálohu: snímka strojov, databáza, nastavenie Home Assistanta.
5. Vyskúša nasadenie nasucho.
6. Nasadí mimo nočného pokoja, keď doma nič dôležité nebeží (budík, alarm, rozhovor).
7. Spustí kontrolu zdravia a skúšku hlasu bez zvuku.
8. Keď kontrola neprejde, vráti predošlú verziu a zálohu, oznámi to človeku a pošle výsledok do kanála.

Po nasadení povie, čo je nové, najviac tromi vetami.

Profil domácnosti a jej doplnky aktualizácia nemení. Ak vydanie potrebuje nové pole profilu, navrhne ho a počká
na potvrdenie.

## Príkazy
`bin/domov aktualizacia` ukáže dostupné vydanie, `bin/domov aktualizuj [verzia]` ho nasadí, `bin/domov vrat`
sa vráti k predošlému. Kódy výsledku sú rovnaké ako pri inštalácii.
