# Google Cast a skupiny reproduktorov

## Na čo to je
Reproduktory, displeje a televízory s Google Cast vie Home Assistant nájsť v domácej sieti a púšťať na nich zvuk. Dom na nich
hovorí odpovede a hlásenia, hrá hudbu a budí. Skupina reproduktorov z aplikácie Google Home hrá rádio vo všetkých izbách naraz,
bez oneskorenia.

## Čo potrebujete
- Reproduktor alebo televízor s Google Cast nastavený v aplikácii Google Home, v tej istej domácej sieti ako počítač.
- Pre hudbu všade skupinu reproduktorov vytvorenú v aplikácii Google Home.
- Zapnuté moduly, ktoré ich použijú, napríklad `hudba` a `budik`.

## Postup pre človeka
1. Reproduktor nastavte v aplikácii Google Home podľa výrobcu.
2. Home Assistant ho sám ponúkne v časti Nastavenia, Zariadenia a služby ako Google Cast. Potvrďte ho a zaraďte do izby (oblasti).
3. Voliteľne vytvorte v aplikácii Google Home skupinu reproduktorov pre celý dom. V Home Assistante sa objaví ako ďalší prehrávač.
4. Zapíšte reproduktory do profilu (časť Nastavenie v Redimo Domov) a spustite `bin/domov sprav 09-moduly`.

## Postup pre agenta
- Smie: navrhnúť doplnenie profilu (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- Skúšobný zvuk na reproduktore prehrá len so súhlasom človeka. Reproduktory v aplikácii Google Home nenastavuje.
- Musí urobiť človek: nastavenie reproduktora a skupiny v Google Home a potvrdenie v Home Assistante.

## Nastavenie v Redimo Domov
V `miestnosti.json` má izba v poli `reproduktor` svoj reproduktor. Skupinu pre celý dom dajte do roly `hudba.skupina` v
`roly.json` ([modul Hudba](../../jadro/moduly/hudba/NAVOD.md)). Televízor s Google Cast patrí do `tv.televizory` len raz, aj keď
ho Home Assistant pozná aj z inej integrácie ([modul Televízor](../../jadro/moduly/tv/NAVOD.md)).

## Ako overíte, že to funguje
Povedzte „Pusti rádio v kuchyni“ a potom „Vypni rádio všade“. So skupinou povedzte „Pusti rádio všade“; hrať majú všetky
reproduktory naraz.

## Časté chyby
- **Reproduktor nehovorí, hudba hrá:** reproduktor sa nedostane k adrese Home Assistanta. V Home Assistante skontrolujte, či má
  nastavenú adresu v domácej sieti.
- **Home Assistant reproduktor nenájde:** reproduktor je v sieti pre hostí alebo v inej časti siete ako počítač.
- **Skupina hrá, ale hlasitosť sa mení len niekde:** skupina nehlási svojich členov; dom vtedy použije reproduktory z izieb.

## Ako to odpojiť a vymazať
Vyberte reproduktor z profilu (pole `reproduktor`, rola `hudba.skupina`), spustite `bin/domov sprav 09-moduly` a v Home
Assistante zmažte jeho zariadenie. Skupinu zmažete v aplikácii Google Home.

## Súkromie a čo odchádza von
Dom posiela zvuk reproduktoru v domácej sieti. Reproduktor a aplikácia Google Home komunikujú s Googlom podľa jeho podmienok,
nezávisle od domu. Rádio sťahuje z internetu každý reproduktor, skupina len raz.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/cast/
- https://developers.google.com/cast

## Overené
Modul Hudba so skupinou prešiel s vymyslenými prehrávačmi (testy). Skutočný reproduktor Google Cast, skupina z aplikácie Google
Home a hovorenie hlásení: zatiaľ neoverené na zariadení.
