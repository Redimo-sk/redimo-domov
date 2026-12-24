# Moduly

Modul je jedna schopnosť domácnosti, napríklad budík alebo kúrenie. Domácnosť si zapne, čo chce. Vypnutý modul v Home
Assistante nič nenechá. Tento popis platí pre každého, kto modul píše alebo upravuje, aj pre agenta domácnosti.

## Z čoho sa modul skladá
Priečinok `jadro/moduly/<id>/`, `<id>` je zo zoznamu modulov v [PROFIL.md](PROFIL.md):

| Súbor | Obsah |
|---|---|
| `modul.json` | názov, čo modul potrebuje, čo si človek nastaví, čo smie použiť AI |
| `balicek.yaml.tpl` | balík pre Home Assistant: pomocníci, automatizácie, skripty |
| `vety.yaml.tpl` | slovenské vety a odpovede; nepovinné |
| `vzorky.json` | vety na skúšku a čo sa má stať |
| `<program>.py` | vyrobí zvuk uvedený v `zvuky`; nepovinné |
| `NAVOD.md` | jedna strana pre človeka: čo to robí, čo povedať, čo nastaviť, ako to vypnúť |

```json
{
  "id": "budik",
  "nazov": "Budík",
  "popis": "Zobudí vás svetlom a zvukom, aj keď nejde internet.",
  "zavisi": ["hlas"],
  "roly": [
    {"rola": "budik.reproduktor", "domena": "media_player", "povinna": true, "viac": false,
     "otazka": "Ktorý reproduktor má budiť?"}
  ],
  "nastavenia": [
    {"entita": "input_datetime.redimo_domov_budik_cas", "predvolene": "07:00:00"}
  ],
  "pre_ai": ["script.redimo_domov_budik_nastav"],
  "zvuky": [{"subor": "budik.wav", "program": "vytvor_melodiu.py"}]
}
```
- `roly`: zariadenia, ktoré modul potrebuje, z `roly.json` domácnosti. Keď povinná rola chýba, modul sa nezapne a človek
  dostane otázku z poľa `otazka`. Modul, ktorý už bežal, ostane dovtedy, ako bol. `domena` je jedna alebo zoznam.
  Rola `svetla.pohyb_{miestnost}` platí pre každú miestnosť zvlášť a nemôže byť povinná.
- `nastavenia`: pomocníci, ktorých človek vidí na stránke Domov, v poradí, v akom ich má vidieť. Predvolená hodnota sa
  nastaví raz, potom ju mení len človek. Aktualizácia ani reštart ju neprepíšu. Po vypnutí a novom zapnutí modulu sa
  začína odznova. Nastavenie, ktoré balík pre túto domácnosť nevytvorí, sa vynechá.
- `pre_ai`: skripty, ktoré smie použiť rozhovor. Každý má `description` a pri každom poli popis po slovensky. Hlasu sa
  ponúkne raz; keď ho človek z ponuky stiahne, program ho nevráti. Ani skript, ani to, čo spúšťa, nesmie volať zámok,
  bránu, alarm, sirénu, kameru, uzáver, ohrev, scénu, automatizáciu ani príkaz mimo Home Assistanta, inak sa modul
  nenasadí. Pri nasadení dostane strážca presný zoznam `pre_ai` zapnutých modulov s odtlačkom ich obsahu aj všetkého, čo
  spúšťajú (`packages/redimo_domov_straz_skripty.yaml`). Povolí len skript zo zoznamu, ktorého skutočný obsah odtlačku
  zodpovedá. Zmenený, premenovaný alebo cudzí skript posúdi ako každý iný. Premennú, ktorá nie je medzi poliami
  skriptu, od AI neprijme.
- Tú istú rolu môže mať viac modulov, človek ju vyplní raz. Otázka a domény sú potom všade rovnaké, napríklad
  `dom.nehlasit`: čo smie ostať otvorené alebo zapnuté a človek o tom nechce počuť.
- `zvuky`: vlastné zvuky modulu, nepovinné pole. Zvuk sa do repozitára nedáva, `program` z priečinka modulu ho vyrobí na
  stroji `mozog` pri každej kontrole aj nasadení. Spustí sa ako `python3 -I <program> <cieľ.wav>`, smie použiť len
  štandardnú knižnicu, má na to minútu a musí dať vždy rovnaký súbor, inak by sa zvuk stále prepisoval. `subor` má tvar
  `[a-z0-9_-]+\.wav`, nemá ho iný modul a výsledok je WAV do 1 MB. V balíku sa prehráva ako
  `media-source://media_source/local/redimo_domov/<subor>`. Modul musí mať náhradu, keď sa zvuk neprehrá.

Neznáme alebo chýbajúce povinné pole v `modul.json` je chyba a nenasadí sa nič.

## Šablóny
Vypĺňajú sa z profilu, keď sa modul nasadzuje. Oddeľovače sú `[[ ]]`, `[% %]` a `[# #]`, takže šablóny Home Assistanta
`{{ }}` a `{% %}` prejdú bez zmeny.

| Meno | Čo je |
|---|---|
| `profil` | načítaný profil domácnosti, pozri PROFIL.md |
| `rola("budik.reproduktor")` | entita alebo `none` |
| `roly("dvere.vchod")` | zoznam entít, aj prázdny |
| `modul("kurenie")` | je modul zapnutý a naozaj sa nasadzuje |
| `hlas` | hlas asistentky: `entita`, `jazyk`, `volby`, a náhradný `miestny`, `miestny_jazyk`; potrebuje ho len modul `hlas` |
| `| y` | hodnota bezpečne vložená do YAML; každý text z profilu ide cez tento filter |
| `| slova` | len písmená, číslice a medzery z textu, aby sa dal použiť vo vete; po ňom ešte `| y` |

- V šablóne nie je žiadna konkrétna entita, meno ani adresa. Keď niečo domácnosť nemá, časť sa vynechá.
- Filter `y` píše hodnotu aj s úvodzovkami. V šablóne `{{ }}` ho preto používaj len v texte, ktorý začína `>-`. Bez
  filtra prejde len číslo, id a entita, iný text je chyba. Rola, ktorá nie je v `modul.json`, je tiež chyba.
- Všetko, čo modul vytvorí, má meno `redimo_domov_<id>…`, `unique_id` alebo `id` rovnako a slovenský názov. Modul
  `hlas` je spoločný základ, jeho veci sa volajú len `redimo_domov_…`.
- Balík smie mať pomocníkov (`input_…`, `counter`, `timer`, `schedule`), `script`, `automation`, `scene`, `template`,
  `mqtt`, `sensor` a podobné entity, `rest_command` a odpovede na vety v `intent_script`. Iné časti program odmietne.
- Cudzie automatizácie, skripty ani pomocníkov modul nemení.

## Čo už je pripravené v module `hlas`
| Vec | Načo |
|---|---|
| `script.redimo_domov_povedz` | povie text: `text`, `miestnost` (id, alebo `dom`), `naliehave` (áno len pri nebezpečenstve); s `naliehave` aj `vsade`: dym, plyn a voda zaznejú aj v izbe s vypnutými hláseniami |
| `script.redimo_domov_napis` | pošle text do telefónov z roly `oznamenia.telefony`, inak ako upozornenie v aplikácii |
| `input_boolean.redimo_domov_ticho` | tichý režim: nič nenaliehavé sa nepovie, len napíše |
| `input_datetime.redimo_domov_noc_od`, `…_noc_do` | noc: platí rovnaké ako pri tichom režime |
| `input_boolean.redimo_domov_dovolenka` | domácnosť je dlhšie preč |
| `redimo_domov.jinja` | makrá: `niekto_doma()`, `cas_slovom()`, `teplota_slovom()`, `zoznam_slovom()`, `pocet_slovom()`, `kde()`, a ešte `cislo_slovom()`, `je_noc()`, `je_ticho()`, `miesto()`, `svetla_domu()`, `poschodia_domu()` |

- `povedz` vráti `povedane` a `napisane`. Hlásenie, ktoré by čakalo viac než minútu, sa len napíše. Pri nebezpečenstve
  hovorí najprv miestny hlas, lebo nepotrebuje internet. Miestnosť, ktorá nemá čím hovoriť, správu napíše, pri
  nebezpečenstve sa ozve celý dom.
- Makro vracia text. `niekto_doma()`, `je_noc()` a `je_ticho()` vrátia `true` alebo prázdny text, preto sa dajú použiť
  v `if` aj v podmienke. Prázdny je dom, len keď to vieme o každom členovi. Neznámy údaj znamená, že niekto doma je.
- `cas_slovom(cas, tvar)` má tvary `je`, `o` a `na`, napríklad „je pol siedmej“, „o siedmej“, „na siedmu“. Presný opis
  každého makra je pri ňom v súbore.

Modul nikdy nehovorí ani neposiela správy inak.

## Ako sa má modul správať
1. **Človek má prednosť.** Čo zmenil rukou, modul nevráti späť, kým nepríde ďalšia prirodzená chvíľa (iný čas, prázdna
   izba, ďalší deň).
2. **Prežije reštart.** Po štarte si z času a stavov zistí, čo má platiť, a dobehne, čo zmeškal, ak to má ešte zmysel.
3. **Výpadok jedného zariadenia nezastaví zvyšok.** Volania majú `continue_on_error`, dôležitá vec má náhradu.
4. **Bez internetu robí všetko podstatné.** Počasie, rádio a AI sú navyše.
5. **Nič citlivé.** Zámky, brány, dvere, garáž, alarm, kamery ani uzávery modul neotvára, neodomyká ani nevypína. Zatvoriť
   vodu pri úniku smie, len keď to vlastník povolil v profile.
6. **Neotravuje.** Tú istú vec pripomenie raz, najviac raz za deň znova. V noci hovorí len pri nebezpečenstve.
7. **Nevymýšľa si.** Keď údaj nie je alebo je starý, povie to alebo ho vynechá. Čo neoverila, netvrdí.
8. **Nezaťažuje.** Reaguje na zmenu stavu alebo najviac raz za minútu. Žiadne nekonečné čakanie, každé čakanie má strop.

## Vety
- Píšu sa s diakritikou, varianty bez nej doplní nástroj sám. Zámery sa volajú `RedimoDomov<Modul><Čo>`.
- Odpoveď je v balíku v `intent_script` s rovnakým menom zámeru. Modul používa len vlastné pravidlá a zoznamy
  `redimo_domov_<id>_…` a z Home Assistanta `area`, `floor` a `name`.
- Slová „prosím“ a „môžeš“ Home Assistant z vety vynechá, vo vzore preto nesmú byť.
- Odpoveď je krátka, v ženskom rode, bez skratiek, čísla a časy slovom tak, ako sa povedia nahlas.
- `vzorky.json` má aspoň desať viet, ako ich ľudia naozaj povedia, a tri podobné, ktorým modul rozumieť nemá:
```json
[{"veta": "zobuď ma o pol siedmej", "zamer": "RedimoDomovBudikNastav", "hodnoty": {"cas": "06:30"}},
 {"veta": "koľko je hodín", "zamer": null}]
```

## Čo ukázal skutočný Home Assistant
Toto virtuálny čas ani pomocník v testoch neodhalia, každý bod raz pokazil hotový modul:
- **Prehrávač v stave `off` nehlási hlasitosť ani stíšenie.** Kto ich chce vrátiť, musí si ich pamätať z času, keď hral.
- **Zvuk sa posiela len ako `media-source://…`.** Adresu `/local/…` integrácia prehrávača často nepreloží.
- **`play_media` nezaručí, že reproduktor hrá.** Počkaj na `playing` so stropom a maj náhradu. Aj `playing` môže byť ticho.
- **Pomocník `input_text` má strop 255 znakov.** Zoznam, ktorý rastie s domácnosťou, patrí do atribútov spúšťaného
  template senzora, ten prežije aj reštart. Kým nemá prvý zápis, je `unknown`, po premenovaní chýba.
- **Pri štarte sú všetky `last_changed` čerstvé.** Podmienku „nezmenilo sa pred chvíľou“ štart preto nesmie použiť.
- **Najprv urob, potom si zapíš, že je hotovo.** Opačne sa po výpadku správa ani povel už nezopakuje.
- **Izba môže mať viac prístrojov toho istého druhu**, napríklad klimatizáciu aj hlavicu. Priemer aj povel sa rátajú zo všetkých.
- **Po polnoci je „zajtra“ ešte dnešné ráno.** V odpovedi hovor deň podľa kalendára, inak si veta odporuje.
- **Udalosť, ktorú modul sám vyvolá, ho nesmie spustiť znova**, a dva behy v tej istej minúte nesmú poslať to isté dvakrát.

## Skúška
`python3 -m pytest -q testy/test_moduly.py` skúša každý priečinok v `jadro/moduly/` sám, netreba ho upravovať. Vety skúša,
len keď sú dostupné balíky `hassil` a `home_assistant_intents`. Správanie modulu si autor vyskúša vo vlastnom teste s
pomocníkom `testy/pomoc_moduly.py`: `vyhodnot()` vyhodnotí šablónu, `Dom` púšťa automatizácie a skripty vo virtuálnom
čase. Skutočný Home Assistant to nenahradí.

Nový modul zmení aj doklad pre človeka a zoznam modulov. Po jeho pridaní preto pustite aj `testy/test_krok_moduly.py` a
`testy/test_krok_odovzdanie.py`. Prvý odsek časti „Čo povedať“ v `NAVOD.md` sa vypíše do dokladu, dajte doň len vety,
ktoré fungujú vždy.

## Nasadenie
`kardea_moduly.py over|nastav` na stroji `mozog`: overí profil a moduly, vyplní šablóny, zapíše súbory do Home Assistanta,
nechá ich skontrolovať a až potom ich načíta. Keď kontrola neprejde, vráti doterajší stav. Vypnutému modulu odstráni jeho
súbory. Robí to krok `09-moduly`. `kardea_moduly.py zoznam` vypíše moduly a čo sa pýtajú.

Zvuky zapisuje do `/media/redimo_domov/`, reštart kvôli nim netreba. Po zápise aj pri kontrole sa Home Assistanta spýta,
či zvuk nájde. Adresu `/local` nepoužívaj, niektoré prehrávače ju neprijmú. Súbor v `/media`, ktorý program sám
nezapísal, neprepíše ani nezmaže. Keď taký súbor má cestu nášho zvuku, nezapíše nič a povie to.

`bin/domov modul zapni|vypni <id>` zmení modul v profile, najprv ho skontroluje a doterajší odloží. V Home Assistante sa
to prejaví krokom `09-moduly`. Poistka teploty je súčasť jadra a nasadí sa vždy.
