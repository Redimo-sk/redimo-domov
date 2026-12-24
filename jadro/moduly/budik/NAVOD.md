# Budík

## Čo to robí
- Pred budením pomaly rozsvieti a potom hrá pokojnú melódiu, od tichej po hlasitosť, ktorú si nastavíte.
- Keď reproduktor nehrá, skúsi hlasovú jednotku v izbe, potom iný reproduktor, a napíše vám do telefónu.
- Keď ho nikto nevypne do troch minút, hrá ďalej a pridá hlas a po jednom ďalšie reproduktory v dome. Raz vám to aj
  napíše. Keď má zvoniť kratšie než šesť minút, pridá ich už v polovici.
- Zazvoní aj po výpadku prúdu alebo reštarte, ak neprešlo viac než 30 minút.
- Keď ho nikto nevypne, po čase prestane sám. Potom vráti hlasitosť, aká bola predtým.

## Čo povedať
- „Zobuď ma o pol siedmej.“ „Nastav budík na šesť tridsať.“ „Zobuď ma o dvadsať minút.“
- „Budík na pracovné dni o šiestej.“ „Budík každý deň o siedmej.“
- „Zajtra ma nebuď“ vynechá jeden deň. „Zruš budík“ ho zruší celý.
- „Kedy mám budík?“
- Keď zvoní: „Odlož budík“ o desať minút, „vypni budík“ alebo „už som hore“.

Keď poviete len „o šiestej“, platí najbližšia šiesta, ranná alebo večerná. Budík na viac dní je vtedy ranný. Odpoveď
vždy povie celý čas aj deň, preto ju počúvnite. Povel platí pre izbu, v ktorej zaznel. Keď v nej budík nie je, platí pre
prvý budík. Nový čas nahradí starý, každá izba má jeden budík.

## Čo nastaviť
| Kde | Čo | Na začiatku |
|---|---|---|
| Hlasitosť budíka | najväčšia hlasitosť, dosiahne ju do dvoch minút | 40 % |
| Budík zvoní najviac | potom prestane sám | 15 minút |
| Rozsvecovať pred budíkom | nula znamená nerozsvecovať | 20 minút |
| Budiť rádiom | keď rádio do 10 sekúnd nehrá, spustí sa melódia | vypnuté |
| Adresa rádia na budenie | internetová adresa stanice | prázdna |

Čas a opakovanie sa dajú zmeniť aj v Home Assistante, volajú sa napríklad „Budík v spálni: čas“.

Tieto veci povedzte svojmu agentovi, zapíše ich do `roly.json` v profile domácnosti:

| Rola | Čo doň patrí |
|---|---|
| `budik.reproduktor` | reproduktory, ktoré majú budiť; prvý je hlavný |
| `budik.svetlo` | stmievateľné svetlo na pomalé rozsvietenie; patrí izbe, v ktorej je v Home Assistante |

## Dobré vedieť
- Budík zvoní aj v noci a v tichom režime. Počas dovolenky zvoní len budík nastavený na raz.
- Pracovné dni sú pondelok až piatok. Sviatky nepozná, večer predtým povedzte „zajtra ma nebuď“.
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
