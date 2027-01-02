# Televízor

## Čo povedať
„Čo beží v televízore?“ „Vypni televízor.“

Podľa toho, čo váš televízor vie, aj:
- „Zapni televízor.“ „Vypni televízor o hodinu.“
- „Stíš televízor“ zníži hlasitosť na polovicu, „Zosilni televízor“ pridá desať. „Hlasitosť televízora na dvadsať.“
- „Zastav televízor.“ „Pokračuj v televízore.“
- „Prepni na HDMI dva.“ „Prepni na Netflix.“ Pri inom názve povedzte aj slovo televízor: „Prepni televízor na
  konzolu.“

„Vypni to“, „stíš to“ a „zosilni“ platia pre televízor, keď v izbe ide on a nie hudba.

Povel platí pre televízor v izbe, kde ste ho povedali. Keď v nej nie je, platí pre prvý televízor zo zoznamu.

## Čo to robí
- Po povele najviac 15 sekúnd sleduje, či ho televízor naozaj splnil, a povie pravdu. Povie aj to, čo televízor nevie.
- **Sám televízor nikdy nezapne.** Zapne ho len na povel.
- Keď asistentka v izbe počúva alebo hovorí, televízor stíši a o tri sekundy po rozhovore hlasitosť vráti. Keď ju medzitým
  zmeníte, nechá vašu. Pozastavený a stlmený televízor nechá tak.
- Večer od šiestej do polnoci raz pripomenie, že televízor beží a v izbe sa aspoň hodinu nikto nepohol. Potrebuje na to v
  izbe snímač pohybu. Keď nikto nie je doma, napíše to do telefónov. V deň, keď modul zapnete, ešte nepripomína.
- Odložené vypnutie platí aj po reštarte. Keď sa zmeškalo o viac než pol hodiny, už sa neurobí.
- Odložené vypnutie zrušíte vetou „Zapni televízor“, alebo keď televízor aspoň na minútu vypnete sami.
- „Ideme pozerať film“ stlmí svetlá v izbe s televízorom a hlásenia, ktoré neponáhľajú, len napíše. Keď televízor vypnete, dom
  svetlá vráti. Robí to modul Svetlá, pozrite jeho návod.

## Počas filmu
Príkazom `bin/domov suhlas tv_pozeranie ano` dovolíte domu rozlíšiť aj prestávku a krátky výpadok.
Stav ostáva doma bez názvu filmu a bez histórie pozerania. Bežné oznamy počkajú do konca filmu alebo do nastavenej lehoty.
Potom prídu len písomne. Poplach, budík, časovač, pripomienka a odpoveď na otázku nečakajú.
Súhlas odvoláte príkazom `bin/domov suhlas tv_pozeranie nie`.

## Čo nastaviť
| Kde | Čo | Na začiatku |
|---|---|---|
| Ako dlho počkať na zapnutie | po 15 sekundách čaká ďalej na pozadí a výsledok napíše | 90 sekúnd |
| Vypnúť televízor v prázdnej izbe | po pripomenutí dve minúty počká a televízor vypne; stačí sa pohnúť a nechá ho | vypnuté |

Kto pri filme dlho sedí bez pohnutia, toho bežný snímač pohybu nevidí. Vypínanie preto zapnite, až keď uvidíte, ako často
dom pripomína zbytočne. V noci a v tichom režime dom pred vypnutím nehovorí, len napíše do telefónu.

Tieto veci povedzte svojmu agentovi, zapíše ich do `roly.json` v profile domácnosti:

| Rola | Čo doň patrí |
|---|---|
| `tv.televizory` | televízory, prvý je hlavný; každý len raz, aj keď ho Home Assistant pozná z viacerých integrácií |
| `tv.dostupnost` | sieťové snímače v poradí televízorov. Ovládač alebo skript sa použije len pri vypnutom televízore a potvrdení nedostupnosti z poslednej minúty |
| `tv.zapnutie` | čím sa zapne televízor, ktorý sa po vypnutí odpojí od siete: vypínač, diaľkový ovládač alebo skript |
| `svetla.pohyb_obyvacka` | snímač pohybu v izbe; za podčiarkovníkom je id izby |

Televízor aj to, čo ho zapína, zaraďte v Home Assistante do tej istej oblasti. Podľa nej sa pozná, čo k sebe patrí.

## Keď to nejde
- **Nezapne sa:** v televízore povoľte zapnutie cez sieť. Keď to nemá, treba rolu `tv.zapnutie`.
- **„Televízor ho nepotvrdil“:** povel odišiel, ale televízor nezmenil stav. Pozrite, či je na sieti.
- **Vypne sa iný televízor:** skontrolujte oblasť televízora a hlasovej jednotky.
- **Nestíši sa pri rozhovore:** televízor musí byť v rovnakej oblasti ako hlasová jednotka, musí hlásiť hlasitosť a dovoliť
  ju nastaviť. Pri hláseniach cez obyčajný reproduktor sa nestišuje.
- **Hlasitosť sa skokom mení hore-dole:** ten istý televízor je v zozname dvakrát. Nechajte ho tam raz.
- **Nepozná zdroj:** povedzte názov tak, ako ho vidíte v Home Assistante pri televízore.
- **„Zastav“ zastaví hudbu:** s modulom Hudba patrí samotné „zastav“ a „pokračuj“ jej. Povedzte „Zastav televízor“.
- **Nepripomína:** snímač pohybu možno neodpovedá. Vtedy dom nevie, či je izba prázdna, a radšej mlčí.

## Ako to vypnúť
`bin/domov modul vypni tv` a potom `bin/domov sprav 09-moduly`.
