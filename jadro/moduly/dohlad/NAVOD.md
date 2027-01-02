# Dohľad

Modul dohľadu je len doplnkové upozornenie. Nie je to certifikovaný hlásič dymu, plynu ani oxidu uhoľnatého a nenahrádza ho. Môže zlyhať, napríklad pri výpadku elektriny, siete alebo snímača. Samostatné hlásiče majte nainštalované a funkčné vždy.

## Čo to robí
- **Voda na zemi, dym, plyn, oxid uhoľnatý:** povie to nahlas všade, aj v noci, v tichom režime, cez dovolenku a v izbe s vypnutými hláseniami. Napíše do telefónov a opakuje po piatich minútach, najviac hodinu, kým nepoviete „Viem o tom“
  alebo snímač neprestane hlásiť.
- **Koniec poplachu:** keď skončí posledný poplach, o ktorom išla správa, napíše jednu správu, čo to bolo, kde a ako dlho to trvalo. Keď sa snímač počas poplachu prestal ozývať, napíše, že koniec nie je potvrdený.
- **Napíše hneď a cez deň raz povie:** mraznička alebo chladnička je vyše pol hodiny teplá; garáž alebo vchod sú otvorené vyše štvrťhodiny; okno ostalo otvorené, keď nikto nie je doma (po 5 minútach), v daždi (po 5 minútach) alebo
  v mraze (po 15 minútach).
- **O jednej veci píše len jeden:** o okne a garáži pri odchode píše modul Odchod a príchod, dohľad garáž pripomenie až o hodinu. O okne v mraze píše Kúrenie, keď je v izbe termostat.
- **Raz večer napíše, čo ostalo na noc otvorené alebo odomknuté**, najskôr o desiatej a až keď sa ukladáte spať: keď poviete „dobrú noc“, alebo keď v obývaných izbách zhasnete a nič nehrá. Keď to nespozná, počká, kým dom utíchne, a správa vtedy
  príde bez zvuku. Čo vám práve vymenovala „dobrú noc“, neopakuje. Keď je zatvorené všetko, mlčí.
- **Raz denne napíše, čo je nové:** slabé batérie, teplomery, ktorých údaj sa týždeň nezmenil, a snímače na batériu, ktoré dlho mlčia: voda, dym a plyn po dvoch dňoch a dôraznejšie, okná, dvere a pohyb po týždni, ostatné po dni. Zariadenie,
  ktoré je v Home Assistante nedostupné, ohlási po dni.
- **Batérie dopredu:** raz denne si zapíše batérie pod 60 % a do dennej správy dá, ktorá sa minie do štyroch týždňov, aj s typom batérie, keď ho Home Assistant pozná. Odhad má po týždni záznamov. Keď údaj skáče alebo stojí mesiace, neodhaduje
  a raz to v dennej správe prizná. Na otázku pri batérii bez záznamu povie, že ešte nemá dosť záznamov.
- **Čo vypadáva:** počíta, koľkokrát a ako dlho zmizlo zariadenie, aj zásuvka zo siete, hneď keď zmizne, aj na pár sekúnd. Vynechá to, čo je v `dom.nehlasit`, telefóny, vysávače, kosačky a prehrávače bez údaja o signáli, lebo televízor po vypnutí
  zmizne bežne. Raz týždenne v správe o údržbe vymenuje, čo vypadlo aspoň trikrát, s jednou radou: nová batéria, opakovač, alebo bližšie k prijímaču. Keď do minúty zmiznú tri a viac zariadení (reštart routera) alebo krátko po štarte Home Assistanta, nepočíta to.
- **Voda tečie a nikto nie je doma:** keď vodomer ukazuje tečenie vyše dvadsať minút a nepolieva sa ani nepracuje práčka či
  umývačka, napíše hneď, aj v noci. Keď správca povolil uzáver, pod správou je tlačidlo Zatvoriť vodu; dom ho zatvorí, až keď ho
  stlačíte, a napíše, ako to dopadlo. Tlačidlo platí najviac deň, kým voda stále tečie a uzáver sa ním ešte nezatvoril. Stlačiť ho môže len správca alebo
  dospelý, ktorého osoba v Home Assistante má účet a je v profile; dieťa, hosť ani neznámy účet nie.
- **Elektrina v noci:** s elektromerom meria spotrebu od polnoci do piatej. Dva týždne sa učí a mlčí, potom ráno raz napíše, keď bola noc aspoň o polovicu a o pol kilowatthodiny nad bežnou.

- **S modulom Prosba o pomoc** o slabej batérii a zariadení, ktoré mlčí, poprosí jedného človeka doma a do správy o údržbe to dá, až keď to nikto neurobí. Namiesto toho, aby o teplej mrazničke a okne v daždi povedal a napísal celému domu, poprosí jedného človeka; keď to neurobí nikto, pripomenie to správa o údržbe. Voda, dym a plyn idú vždy všetkým a hneď.

## Čo povedať
„Je všetko v poriadku?“ „Viem o tom.“ „Kontroluj dvere a okná na noc.“ „Nekontroluj už dvere na noc.“ „Ktoré batérie sa čoskoro minú?“

Odpoveď povie aj to, na čo dom nevidí a čo nestráži. „Viem o tom“ stíši len to, čo práve hlási. Keď snímač prestane
hlásiť a o chvíľu začne znova (po viac než dvoch minútach), je to nové upozornenie.

## Čo nastaviť
| Kde | Na začiatku |
|---|---|
| Večer napísať, čo ostalo otvorené | zapnuté, v dome, kde dohľad už bežal, vypnuté |
| Čo ostalo otvorené, najskôr o | 22:00 |
| Správa o údržbe o | 17:00 |
| Mraznička je príliš teplá nad | -10 °C |
| Chladnička je príliš teplá nad | 8 °C |

Snímače vody, dymu, plynu, okien a garážové brány nájde dom sám, ak majú v Home Assistante správny druh. Dajte im aj
oblasť izby, aby vedel povedať, kde to je. Ostatné povedzte svojmu agentovi, zapíše to do `roly.json`:

| Rola | Čo doň patrí |
|---|---|
| `chladenie.mraznicka`, `chladenie.chladnicka` | teplomery v mrazničke a chladničke |
| `dvere.vchod`, `dvere.garaz` | snímače na vchodových dverách a garáži |
| `pocasie.dazd`, `pocasie.teplota` | dažďový snímač a vonkajší teplomer; bez nich platí predpoveď počasia |
| `voda.uzaver` | motorový uzáver vody pre celý dom |
| `spotreba.vodomer` | vodomer alebo prietokomer celého domu; vodomer s druhom voda nájde dom sám |
| `spotreba.elektromer` | elektromer celého domu v kWh |
| `dom.nehlasit` | čo smie ostať otvorené alebo zapnuté, napríklad snímač vody v jazierku; čo sem dáte, na to dohľad neupozorní vôbec |

- **Dažďový snímač určite uveďte v `pocasie.dazd`**, inak ho dom berie ako vodu na zemi.
- Pri úniku plynu dom uzáver nespína. Pri vode na zemi ho zatvorí sám, len keď to správca povolil (`citlive.ventily` v `domacnost.json`). Keď sa nezatvorí, skúsi to pri každom
  opakovaní znova. Otvoríte ho vždy vy a potom ho už nechá tak. Keď je
  uzáver v Home Assistante ako vypínač, spravte z neho pomocníka „Zmeniť typ vypínača“ na ventil.
- Telefóny nastavíte v module Hlásenia (`oznamenia.telefony`).

## Keď to nejde
- Opýtajte sa „Je všetko v poriadku?“ Dom vymenuje, na čo nevidí.
- „Bez nového údaja“: vymeňte batériu a pozrite, či snímač vidno v Home Assistante. Niektoré snímače sa samy ozývajú
  zriedka, potom správa nemusí znamenať poruchu.
- Skúška: navlhčite snímač vody a dom sa musí ozvať. Zopakujte ju aspoň dvakrát do roka.

## Ako to vypnúť
`bin/domov modul vypni dohlad` a potom `bin/domov sprav 09-moduly`. Dom potom na vodu, dym ani plyn neupozorní.

## Svetlá pri poplachu

V roli `svetla.poplach` vyberte hlavné svetlá a zapnite „Rozsvietiť vybrané svetlá pri poplachu“.
Na začiatku je táto možnosť vypnutá. Pri vode, dyme alebo oxide uhoľnatom sa svetlá rozsvietia naplno.
Pri úniku plynu sa svetlá nespínajú ani pri súbežnom poplachu. Po potvrdenom konci sa vráti pôvodný jas
a predtým zhasnuté svetlá zhasnú. Čo ste medzitým zmenili, ostane tak. Voliteľnú ústredňu `dohlad.alarm`
dom iba číta. Na bezpečný návrat čaká najviac dve hodiny. Reštart ani obnovenie spojenia svetlá nerozsvieti.
