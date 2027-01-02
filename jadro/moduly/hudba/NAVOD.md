# Hudba

## Čo to robí
- Pustí rádio alebo vašu hudbu v jednej izbe alebo všade, kde je reproduktor. **Sama ju nikdy nezačne** a hlasitosť bez
  povelu nemení, okrem stíšenia pri rozhovore a stropu v noci.
- Overí, že hudba naozaj hrá. Keď stanica nejde, do desiatich sekúnd skúsi záložnú adresu. Ak nepomôže ani tá alebo
  neodpovedá reproduktor, povie to. V noci a v tichom režime to len napíše.
- Keď sa s domom rozprávate, hudbu v izbe stíši a potom vráti. Ak hlasitosť medzitým zmeníte, nechá vašu.
- Keď hudbu preruší hlásenie na tom istom reproduktore, po ňom ju vráti. V noci, v tichom režime a keď ste hudbu
  pozastavili, ju nevráti. Naopak hudba hlásenie nikdy nepretne: kým dom hovorí, s púšťaním aj zastavením počká.
- V noci a v tichom režime ju stíši najviac na hlasitosť z nastavení. Ak si potom pridáte na reproduktore, ostane tak.
  Ráno hlasitosť sama nezvýši.
- Keď sa hudby dlho nikto nedotkne, sama skončí. Po výpadku prúdu ju znova nepustí.
- Kým ste hore, nerobí ani jedno: nestíši ju, aj keď je už noc, ani ju sama neskončí. Počká, kým dom utíchne.
- Kým zvoní budík, hudbu nepustí v žiadnej izbe.

## Čo povedať
„Pusti rádio.“ „Ďalšia.“ „Stíš.“ „Zosilni.“ „Hlasitosť na tridsať.“ „Čo to hrá?“ „Zastav hudbu.“ „Vypni hudbu o pol hodiny.“

„Pusti Rádio Expres.“ „Pusti rádio v kuchyni.“ „Vypni rádio všade.“ „Pusti hudbu“ hrá vaše pesničky v náhodnom poradí.

- Keď izbu nepoviete, platí tá, v ktorej ste. Ak v nej nič nehrá, „stíš“ či „zastav hudbu“ platí pre izbu, kde hrá.
- „Vypni to“, „zastav to“, „stíš to“ a „zosilni“ platia pre to, čo v izbe ide: hudbu, a keď nehrá, televízor.
- „Ďalšia“ pustí pri rádiu nasledujúcu stanicu, pri vašej hudbe inú pesničku. Platí všade, kde hrá to isté.
- „Pokračuj v hudbe“ do štyroch hodín od zastavenia hlasom pustí rovnakú stanicu alebo skladbu od začiatku v pôvodnej izbe.
  Pri samotnom „pokračuj“ má prednosť pozastavený film.
- Po súhlase s rozpoznaním pozerania hudbu pustíte v inej izbe. V izbe s filmom dom povie, prečo hudbu nepustil.
- Stanice na začiatku: Rádio Slovensko, Regina, Devín, FM, Expres, Európa 2, Melody, Rock, Fun rádio a Vlna.

## Čo nastaviť
| Kde | Čo | Na začiatku |
|---|---|---|
| Obľúbená stanica | hrá, keď poviete len „pusti rádio“ | prvá v zozname |
| Najvyššia hlasitosť v noci | platí aj v tichom režime | 25 % |
| Skončiť bez zásahu po | čas od posledného povelu alebo zmeny hlasitosti na reproduktore | 180 minút |

**Vaša hudba:** zvukové súbory skopírujte do priečinka `hudba` v médiách Home Assistanta (`/media/hudba`). Musia byť
priamo v ňom, podpriečinky sa neprehrávajú.

Tieto veci povedzte svojmu agentovi, zapíše ich do profilu domácnosti:
- ktorý reproduktor patrí do izby (`reproduktor` v `miestnosti.json`),
- ktorá hlasová jednotka je v izbe (`satelit` tamže); podľa nej sa hudba pri rozhovore stíši,
- vaše ďalšie stanice v súbore `moduly/hudba.json`:

```json
{"stanice": [
  {"id": "vzor", "meno": "Rádio Vzor", "vyslovnosti": ["vzora"],
   "adresy": ["https://radio.example/zive.mp3", "https://zaloha.example/zive.mp3"]}
]}
```
- `id` sú malé písmená bez diakritiky a číslice, prvé je písmeno. Stanica nahradí pôvodnú s rovnakým `id` alebo menom.
- `vyslovnosti` sú ďalšie tvary, ktoré hovoríte. Nie sú povinné.
- `adresy` sú priame adresy vysielania, nie webová stránka rádia. Prvá je hlavná, druhá záložná a nie je povinná.
- Po zmene spustite `bin/domov sprav 09-moduly`. Keď je v zozname chyba, vypíše sa, čo opraviť, a nič sa nezmení.

## Keď to nejde
- **Stanicu sa nepodarilo pustiť:** skúste inú. Ak nehrá žiadna, nejde internet alebo reproduktor. Ak nehrá len jedna,
  zmenila adresu a agent ju opraví v zozname.
- **„Priečinok s hudbou je prázdny alebo sa nedá prečítať“:** skontrolujte súbory v `/media/hudba` a či je reproduktor
  zapnutý.
- **„V ktorej miestnosti to má hrať?“:** izba, kde ste, nemá reproduktor. Povedzte povel aj s izbou.
- **Nejde zosilniť:** keď dom spí a v tichom režime platí najvyššia hlasitosť z nastavení. Pridať sa dá na reproduktore alebo
  povedzte „som hore“.
- **Hudba sama skončila:** predĺžte čas v nastavení „Skončiť bez zásahu po“.
- **„Toto som nepustila ja“:** hudbu pustil niekto z telefónu. Zastaviť, stíšiť aj zosilniť ju dom vie, ďalšiu pesničku
  vyberte v telefóne.
- **V rôznych izbách hrá rádio s oneskorením:** vytvorte u výrobcu skupinu reproduktorov pre celý dom a jej prehrávač
  priraďte do roly `hudba.skupina`. Pri povele „všade“ bude hrať skupina. Hlasitosť mení dom každému členovi zvlášť.
  Ak prehrávač členov nehlási, použijú sa reproduktory z miestností. Bez skupiny si každý sťahuje hudbu sám.

## Ako to vypnúť
`bin/domov modul vypni hudba` a potom `bin/domov sprav 09-moduly`. Vaše súbory s hudbou aj zoznam staníc ostanú.
