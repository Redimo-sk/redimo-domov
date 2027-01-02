# Spotrebiče a vysávač

## Čo povedať
„Skončila už práčka?“ „Je umývačka hotová?“ „Povysávaj.“ „Vysávač domov.“ „Prečo dnes vysávač neupratal?“

## Čo to robí
- **Povie raz, keď práčka, sušička alebo umývačka skončí.** Spozná to z odberu inteligentnej zásuvky alebo zo stavu spotrebiča
  pripojeného k sieti.
- Prestávka uprostred prania ani výpadok zásuvky koniec nie je. Keď dom práčku kus času nevidel, povie to.
- **V noci, v tichom režime a do prázdneho domu nehovorí.** Povie to ráno, keď je už niekto hore, najneskôr o deviatej, alebo
  po návrate.
- Po hodine raz pripomenie, že práčku ešte nikto neotvoril. Len keď má na dvierkach snímač. Keď je zapnutá Prosba o pomoc,
  poprosí o to jedného človeka namiesto celého domu, rovnako o plný kôš a poruchu vysávača.
- **Spotrebič nikdy nevypne** ani nezapne, len číta.
- **Pošle vysávač upratovať**, zastaví ho alebo ho vráti na nabíjačku. Raz povie, že má poruchu, plný kôš alebo sa nerozbehol.
- Na otázku povie, prečo dnes neupratal.

## Čo nastaviť
| Na stránke Domov | Čo |
|---|---|
| Povedať, keď spotrebič skončí | zapnuté; to isté urobí veta „neoznamuj koniec prania“ |
| Skončila po toľkých minútach pokoja | práčka 8, sušička 5, umývačka 30; keď sa ozýva príliš skoro, pridajte |
| Spotrebič pracuje od | 10 wattov; menší odber je len displej alebo kontrolka |
| Povedať, keď vysávač stojí alebo má plný kôš | zapnuté; to isté urobí veta „neupozorňuj na vysávač“ |
| Vysávať, keď nikto nie je doma | vypnuté; zapne to aj veta „vysávaj, keď nie sme doma“ |
| Vysávať najskôr o, začať najneskôr o | od deviatej do siedmej večer, raz za deň a štvrť hodiny po odchode posledného |

Zariadenia povedzte svojmu agentovi, patria do `roly.json`:
- `spotrebice.pracka`, `spotrebice.susicka`, `spotrebice.umyvacka`: snímač odberu zásuvky vo wattoch, alebo stav spotrebiča,
- `spotrebice.pracka_dvere`, `spotrebice.susicka_dvere`, `spotrebice.umyvacka_dvere`: snímač otvorenia, nepovinný,
- `spotrebice.vysavac` a `spotrebice.vysavac_kos`: vysávač a snímač plného koša, ak ho má.

## Dobré vedieť
- Zásuvka musí vedieť merať odber a uniesť spotrebič. Práčka, sušička aj umývačka berú aj viac než 2 000 wattov.
- Umývačka, ktorá na konci suší bez prúdu, sa ozve až po nastavenej pol hodine.
- Sama vysávač pošle, len keď o každom z domu vie, či je preč. Kto sa vráti skôr, toho hluk nečaká, vysávač ide na nabíjačku.
- Keď vysávač dnes zastavíte, dom ho v ten deň sám nepustí.
- „Povysávaj v kuchyni“ funguje pri vysávačoch, ktoré izby poznajú. Vetu obslúži Home Assistant sám.
- Funguje bez internetu. Vysávač alebo spotrebič, ktorý sa ovláda len cez internet výrobcu, bez neho nepôjde.

## Ako to vypnúť
`bin/domov modul vypni spotrebice` a potom `bin/domov sprav 09-moduly`.
