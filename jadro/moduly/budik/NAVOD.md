# Budík

## Čo to robí
- Pred budením pomaly rozsvieti a potom hrá pokojnú melódiu, od tichej po hlasitosť, ktorú si nastavíte.
- Keď reproduktor nehrá, skúsi hlasovú jednotku v izbe, potom iný reproduktor, a napíše vám do telefónu.
- Keď ho nikto nevypne do troch minút, hrá ďalej a pridá hlas a po jednom ďalšie reproduktory v dome. Raz vám to aj
  napíše. Keď má zvoniť kratšie než šesť minút, pridá ich už v polovici.
- V jednej izbe môže zvoniť viacerým ľuďom, každému v jeho čase. Na tú istú minútu zvoní raz a raz sa aj vypne.
- Budík na pracovné dni vynechá sviatky a voľno zo spoločného kalendára. Večer predtým to povie.
- Zazvoní aj po výpadku prúdu alebo reštarte, ak neprešlo viac než 30 minút.
- Keď ho nikto nevypne, po čase prestane sám. Potom vráti hlasitosť, aká bola predtým.

## Čo povedať
- „Zobuď ma o pol siedmej.“ „Nastav budík na šesť tridsať.“ „Zobuď ma o dvadsať minút.“
- „Budík na pracovné dni o šiestej.“ „Budík každý deň o siedmej.“
- „Zobuď ma aj o siedmej“ pridá ďalší budík.
- „Zajtra ma nebuď“ vynechá jeden deň, pri viacerých „vynechaj zajtra budík o šiestej“. „Zruš budík“ ho zruší celý.
- „Cez sviatky ma nebuď.“ „Buď ma aj cez sviatky.“ „Večer sa ma opýtaj na budík.“
- „Kedy mám budík?“
- Keď zvoní: „Odlož budík“ o desať minút, „vypni budík“ alebo „už som hore“.

Keď poviete len „o šiestej“, platí najbližšia šiesta, ranná alebo večerná. Budík na viac dní je vtedy ranný. Odpoveď
vždy povie celý čas aj deň, preto ju počúvnite. Povel platí pre izbu, v ktorej zaznel. Keď v nej budík nie je, platí pre
prvý budík.

Nový čas nahradí váš doterajší. Budík na každý deň tým nezmizne: „zobuď ma zajtra o ôsmej“ platí len zajtra a potom zvoní ako
zvyčajne. V jednej izbe môžu byť tri budíky. Hlasová jednotka nevie, kto hovorí, preto pri budíku pre iného člena domácnosti
povedzte meno, napríklad „zobuď Petra o šiestej“ alebo „zruš budík pre Petra“. Bez mena zmeníte ten, pri ktorom meno nie je. Budík
s iným menom dom sám nezmení ani nezruší.

## Čo nastaviť
| Kde | Čo | Na začiatku |
|---|---|---|
| Hlasitosť budíka | najväčšia hlasitosť, dosiahne ju do dvoch minút | 40 % |
| Budík zvoní najviac | potom prestane sám | 15 minút |
| Rozsvecovať pred budíkom | nula znamená nerozsvecovať | 20 minút |
| Budík na pracovné dni cez sviatky a voľno | nezvoní, zvoní, alebo zvoní a deň vopred to povie | nezvoní |
| Večer sa opýtať, keď na zajtra nie je budík | len pred pracovným dňom, najviac raz za večer | vypnuté |
| Budiť rádiom | keď rádio do 10 sekúnd nehrá, spustí sa melódia | vypnuté |
| Adresa rádia na budenie | internetová adresa stanice | prázdna |

Čas a opakovanie sa dajú zmeniť aj v Home Assistante, volajú sa napríklad „Budík v spálni: čas“.

Tieto veci povedzte svojmu agentovi, zapíše ich do `roly.json` v profile domácnosti:

| Rola | Čo doň patrí |
|---|---|
| `budik.reproduktor` | reproduktory, ktoré majú budiť; prvý je hlavný |
| `budik.svetlo` | stmievateľné svetlo na pomalé rozsvietenie; patrí izbe, v ktorej je v Home Assistante |
| `kalendar.rodina` | spoločné kalendáre domácnosti, podľa nich pozná voľno |

## Dobré vedieť
- Budík zvoní aj v noci a v tichom režime. Počas dovolenky zvoní len budík nastavený na raz.
- Sviatky sú dni, v ktoré sa na Slovensku nepracuje, aj Veľký piatok a Veľkonočný pondelok. 1. september, 28. október a
  17. november sú pracovné dni. Budík na raz a na každý deň zvoní aj na sviatok.
- Voľno je celodenná udalosť, ktorá sa volá „Voľno“ alebo „Dovolenka“. „Dovolenka Petra“ platí len pre Petrov budík. Keď sa
  kalendár dlhšie než deň nedá prečítať, budík radšej zazvoní.
- V dome, kde budík bežal už pred touto verziou, zvoní cez sviatky ďalej a večer predtým to povie. Zmeníte to vetou „cez
  sviatky ma nebuď“.
- Svetlo, ktoré pri svitaní sami zhasnete alebo prestavíte, už nechá tak.
- Keď budík počas svitania zrušíte, vypnete alebo presuniete, svetlo, ktoré rozsvietil, znova zhasne. Po zazvonení svieti
  ďalej.

## Keď to nejde
- **Nezvoní v izbe:** pustite na reproduktore hudbu. Ak nehrá, je vypnutý alebo bez Wi-Fi.
- **Namiesto melódie hovorí:** je to náhrada pri poruche, melódia sa neprehrala. Povedzte to svojmu agentovi, zvuk
  skontroluje príkazom `bin/domov over 09-moduly` a doplní príkazom `bin/domov sprav 09-moduly`.
- **Je slabý:** zvýšte Hlasitosť budíka a odskúšajte ho: „Zobuď ma o dve minúty.“

## Ako to vypnúť
`bin/domov modul vypni budik` a potom `bin/domov sprav 09-moduly`. Nastavené budíky sa tým zmažú.
