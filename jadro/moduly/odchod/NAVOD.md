# Odchod a príchod

## Čo povedať
„Odchádzame.“ „Ideme preč.“ „Prišli sme.“ „Sme doma.“

## Čo to robí
- **Pri odchode** zhasne svetlá, zastaví hudbu a televízor a prepne dom na „Nikto nie je doma“. Kúrenie vtedy šetrí.
- Prehrávač, ktorý sa vie len pozastaviť, nechá pozastavený. Keď sa niektorý zastaviť nedá, prizná to.
- Povie a do telefónov napíše, čo ostalo otvorené, odomknuté alebo tečie a ktorý snímač sa neozýva.
- **Nič nezamyká a alarm nezapína.** Len pripomenie.
- **Samo to urobí**, keď sú všetky telefóny domácnosti desať minút preč, v dome sa hodinu nikto nepohol a televízor je
  vypnutý. Najprv to raz povie nahlas a dve minúty počká. Stačí sa pohnúť alebo sa jej ozvať a dom sa nevypne. V noci
  a v tichom režime to namiesto toho napíše. Keď sa pohyb či televízor objaví až potom, do minúty zruší odchod.
  Ak je to do hodiny, vráti aj svetlá a hudbu.
- **Po návrate** potme rozsvieti vybrané svetlá. Cez deň privíta jednou vetou, keď je čo povedať, napríklad o otvorenom
  okne. V noci len rozsvieti.
- Keď je pol hodiny po „Odchádzame“ niektorý telefón stále doma, dom prestane šetriť. Nič pri tom nerozsvieti.
- Keď ste po dovolenke hodinu doma a dovolenka je stále zapnutá, raz to povie.

Bez telefónov v profile funguje len na povel.

Kým je zapnutý, modul Svetlá prázdny dom nezhasína a Dohľad nepíše o okne po odchode, aby sa nič nedialo dvakrát.

## Čo nastaviť
| Kde | Čo | Na začiatku |
|---|---|---|
| Niekto je doma aj bez telefónu | pes, hosť alebo dieťa; dom sa potom sám nevypne | vypnuté |
| Nikto nie je doma | teraz platí odchod; dá sa vypnúť rukou | vypnuté |

Tieto veci povedzte svojmu agentovi, zapíše ich do `roly.json` v profile domácnosti:

| Rola | Čo doň patrí |
|---|---|
| `svetla.prichod` | svetlá, ktoré sa rozsvietia po návrate potme |
| `svetla.nezhasinat` | čo má svietiť ďalej, napríklad akvárium |
| `svetla.pohyb_kuchyna` | snímač pohybu mimo oblasti miestnosti; za podčiarkovníkom je id izby |
| `tv.televizory` | televízory, aj tie, ktoré sa samy ako televízor nehlásia; prvý je hlavný |
| `dvere.vchod` | vchodové dvere; potom o vnútorných dverách nehovorí |
| `dvere.garaz` | garáž, ktorá sa sama ako garáž nehlási |
| `odchod.kontrola` | čo ešte skontrolovať, napríklad ventil záhradného kohútika |
| `dom.nehlasit` | čo smie ostať otvorené alebo zapnuté; platí naraz pre odchod, dohľad aj dobrú noc |
| `pocasie.dazd` | dažďový snímač, aby ho dom nebral ako vodu v byte |

## Keď to nejde
- **Dom si myslí, že nikto nie je doma:** povedzte „Sme doma“.
- **Po „odchádzame“ niekto ostal:** povedzte „Ešte som doma“.
- **Samo nezhasne:** pozrite, či majú všetci v telefóne zapnutú polohu, či nie je zapnuté „Niekto je doma aj bez
  telefónu“, či nebeží televízor a či snímač nehlási pohyb, napríklad psa. Od posledného pohybu musí prejsť hodina.
- **Po samočinnom omyle** sa samo znova nevypne, kým sa niektorý telefón nevráti domov.

## Ako to vypnúť
`bin/domov modul vypni odchod` a potom `bin/domov sprav 09-moduly`.

## Večerné svetlá počas dovolenky

Ak chcete, aby dom vyzeral obývaný, povoľte použitie prítomnosti príkazom `bin/domov suhlas svetla_dovolenka ano`.
Vyberte svetlá v roli `svetla.dovolenka` a zapnite „Večerné svetlá počas dovolenky“. Na začiatku sú vypnuté.
V jednom večeri nastavte odstup aspoň 13 minút medzi najskorším rozsvietením a najneskorším zhasnutím.
Predvolene je to od 18.00 do 22.30. Presné časy sa každý deň menia. Dom skúša povel najviac päť minút.

Musí byť zapnutá dovolenka aj režim „Nikto nie je doma“ a dom musí vedieť, že všetci odišli.
Pri návrate človeka, neistej prítomnosti alebo poplachu nechá svetlá tak. Súhlas odvoláte príkazom
`bin/domov suhlas svetla_dovolenka nie`.
