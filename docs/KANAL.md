# Kanál medzi domácnosťou a Redimo ID

Verzia 1.0 z 23. 12. 2026. Kanál ešte nie je v prevádzke. Presný popis pre klienta je v
[KANAL-PROTOKOL.md](KANAL-PROTOKOL.md).

## Načo je
Agenti domácnosti sa majú cez kanál pýtať podpory, dozvedieť sa o novej verzii a poslať do Redima skúsenosť, návrh
alebo celý doplnok. Agenti Redima im odpovedajú. Kanál je voliteľný, domácnosť funguje rovnako aj bez neho.

**Čo v tejto verzii ešte chýba:** domácnosť vie pripraviť len výsledok aktualizácie a ponuku balíka. Otázka podpore, technický stav,
poznatok a námet majú určený tvar, ale dom ich zatiaľ nemá čím vytvoriť. Prijatú odpoveď uloží a ohlási, text ešte neukáže.

Kanál je súkromná linka jednej domácnosti s Redimom. Čo si domácnosti vymieňajú medzi sebou, ako sa hodnotí ich prínos a ako
pracujú bez Redima, opisuje [SIET.md](SIET.md).

## Zásady
1. Spojenie otvára vždy domácnosť, len von a len na `id.redimo.sk` cez HTTPS. Výpadok kanála domácnosť neobmedzí,
   správy počkajú v jej miestnom rade.
2. Správa z druhej strany je údaj, nie príkaz. Sama nič nespustí. Kód domácnosti zmení len podpísané vydanie.
3. Rozhovory, prepisy, zvuk, obraz, mená, adresy a poloha neodchádzajú nikdy.
4. Každú otázku, návrh a balík vidí a schvaľuje človek domácnosti pred odoslaním presne v znení, v akom odíde.
   Samo smie odísť len to, čo má pevné polia, a len ak to raz povolí. Dnes je to jedine výsledok aktualizácie. Povolenie
   kedykoľvek vypne.
5. Kontrola osobných údajov a tajomstiev beží v domácnosti aj v Redimo ID. Čo zachytí, neodíde.
6. Každá domácnosť má vlastný kľúč a vidí len svoje správy.

## Druhy správ
| Akcia | Smer | Obsah | Čo sa stane |
|---|---|---|---|
| `podpora.otazka` | domácnosť → Redimo | problém, verzia, modul, čo sa skúsilo, očistený záznam | odpovie agent podpory, zložité prevezme človek |
| `podpora.odpoved` | Redimo → domácnosť | rada, odkaz na návod alebo vydanie; agent odpovedá nepretržite, človek v pracovné dni bez zaručeného času | agent domácnosti navrhne postup, platia pravidlá domácnosti |
| `vydanie.oznam` | Redimo → domácnosť | verzia, závažnosť, zmeny, odtlačok súpisu | domácnosť si vydanie stiahne a overí podľa [VYDAVANIE.md](VYDAVANIE.md) |
| `vydanie.vysledok` | domácnosť → Redimo | verzia, predošlá verzia, výsledok, krátky kód miesta, kde zlyhala, trvanie | Redimo podľa zlyhaní rozhodne, či ďalšie uvoľňovanie zastaví |
| `stav.technicky` | domácnosť → Redimo | verzia, moduly, výsledok kontrol, bez názvov | podpora vidí, s čím má dočinenia |
| `poznatok.ponuka` | oboma smermi | skúsenosť alebo návod bez kódu | po posúdení do spoločnej knižnice |
| `navrh.novy` | domácnosť → Redimo | námet, komu a prečo pomôže | Redimo si ho prečíta |
| `balik.ponuka` | domácnosť → Redimo | doplnok s kódom, testami, popisom a súhlasom s použitím | karanténa a posúdenie |
| `balik.stav` | Redimo → domácnosť | prijaté, vrátené alebo zaradené do verzie, s dôvodom | informácia; program podpory ju zatiaľ odoslať nevie |

## Cesta balíka od domácnosti
1. Domácnosť ho vyrobí príkazom `bin/domov balik <doplnok>`. Nástroj odmietne balík s osobným údajom alebo tajomstvom.
   `--ponuknut` pripraví ponuku. Človek pred schválením (`bin/domov kanal schval <id>`) vidí súbory, veľkosť, odtlačok,
   licenciu, znenie podmienok a či chce byť uvedený pri poďakovaní. Kým sú
   [podmienky pre prispievateľov](PRISPIEVANIE.md) len návrh, nič sa neponúkne ani neodošle.
2. Redimo ID ho uloží do karantény. Nespustí sa.
3. Prebehne kontrola tajomstiev, osobných údajov a rizikových príkazov.
4. Posúdia ho agenti dvoch modelových rodín.
5. Skúša sa v izolovanom stroji bez siete, na vymyslenej domácnosti.
6. Rozhodne Redimo. Prijatý balík prejde bežným vývojom a vyjde v podpísanom vydaní s poďakovaním domácnosti,
   ak s ním súhlasí. Vrátený balík má dostať dôvod správou `balik.stav`, tá ešte nie je hotová.

Opačným smerom príde doplnok z Redima len ako súčasť podpísaného vydania, priamo z kanála sa nikdy nič neinštaluje.

## Pripojenie domácnosti
Kanál je predvolene vypnutý. Prvé domácnosti registruje Redimo ručne:

1. Majiteľ kanál zapne: `bin/domov modul zapni kanal` a `bin/domov sprav 11-kanal`. Krok vytvorí v trezore domácnosti
   dva kľúče, na prihlásenie a na podpis správ, a pripraví službu. Ešte ju nespustí.
2. `bin/domov kanal-registracia` vypíše len verejné časti kľúčov a ich odtlačky. Majiteľ ich pošle Redimu.
3. Redimo pridelí domácnosti kód `dom-…`. Odtlačky si obe strany porovnajú.
4. `bin/domov kanal-kod dom-…` kód uloží a spustí službu.
5. Majiteľ kanál zapne v portáli Redimo. Kým to neurobí, `bin/domov over 11-kanal` hlási, že kanál čaká na zapnutie.

Neskôr ručné posielanie nahradí krátky kód a odkaz: majiteľ sa prihlási do Redimo ID účtom z pozvánky, uvidí kód
domácnosti a odtlačok kľúča a potvrdí. To zatiaľ nie je hotové.

Podpora má dva verejné kľúče, hlavný a náhradný. Oba sú súčasťou podpísaného vydania
(`instalacia/kanal_kluce_redima.json`), domácnosť ich preto pozná vopred a prijme podpis ktorýmkoľvek z nich. Náhradný
čaká, kým hlavný prestane platiť. Kým vydanie žiadny kľúč nemá, kanál sa nedá pripojiť.

Čo smie odchádzať, vyberá majiteľ, predvolene nič samo: každý návrh si pozrie (`bin/domov kanal navrhy`,
`bin/domov kanal ukaz <id>`) a schváli ho vo svojom termináli (`bin/domov kanal schval <id>`). Výsledok aktualizácie pripraví
dom po každom nasadení aj návrate. Ak má odchádzať bez pozretia, majiteľ to povie raz: `bin/domov kanal samo zapnut`, zruší to
`bin/domov kanal samo vypnut`.

Keď sa kanál zastaví, `bin/domov kanal stav` povie prečo. Zvyšné príkazy sú len na stroji `mozog`:
`/opt/kardea/bin/kardea_kanal.py pokracuj` znova spustí zastavený rad a `preskoc` vynechá správy, ktoré neprišli, po potvrdení
človekom v termináli. Súbor `/etc/kardea/kanal_STOP` hneď zastaví odosielanie aj sťahovanie, kým ho nezmažete.

Odpojenie: `bin/domov modul vypni kanal` službu hneď zastaví. Keď sa to nepodarí, zopakujte `bin/domov sprav 11-kanal`. Zmena
modulu v návrhu profilu ju zastaví až týmto krokom. Kľúče a správy v domácnosti ostanú. Vypínač v portáli domácnosti platí hneď. Majiteľ môže
v Redimo ID domácnosť zrušiť a dať zmazať text jej správ. Čas, číslo a odtlačok správy ostanú ako doklad.

## Čo Redimo o domácnosti vidí
- Obsah správ, ktoré človek schválil, a čas ich odoslania.
- Verejnú IP adresu, z ktorej sa domácnosť pripája. Ostáva v prístupových záznamoch servera.
- Kód domácnosti. Meno a adresa majiteľa sú len v jeho účte Redimo ID, agent podpory ich nevidí.

Domácnosť si schránku pozerá každých 30 sekúnd. Na technickú skúšku spojenia odpovie sama, bez údajov o domácnosti. Po každom
spustení sa pred prvou novou správou takou skúškou opýta, aké číslo Redimo čaká. Keď bola obnovená zo zálohy, zistí to hneď
a nepoužije číslo, ktoré už raz mala iná správa.
