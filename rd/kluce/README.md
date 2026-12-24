# Verejné kľúče vydania Redima Domov

V tomto priečinku sú verejné kľúče (`*.pub`, formát PEM), ktorými domácnosť overuje
podpis súpisu `SUPIS.sig` každého vydania. Súkromné kľúče sem nikdy nepatria — tie sú len
v trezore Redima a vydávací nástroj ich nikdy nevypíše ani neukladá na disk.

## Prečo sú kľúče dva

V každom vydaní sú vždy dva verejné kľúče:

1. **používaný** — tým sa bežne podpisujú vydania;
2. **záložný** — drží sa v trezore mimo bežnej prevádzky.

Dva kľúče znamenajú, že pri strate alebo kompromitácii jedného z nich druhá strana stále
vie, čo je ešte dôveryhodné, a nový kľúč sa dá ohlásiť vydaním podpísaným tým starým.
Keď sa kľúč mení, nové vydanie to oznámi a domácnosť starý kľúč po čase vyradí.

## Kto kľúče dodáva

Kľúče dodáva výhradne autorita Redima (trezor Redima) spolu s vydaním. Do tohto
priečinka ich vkladá iba oprávnený človek pri príprave vydania, nie žiadny automat
v domácnosti. Ak sem nie je dodaný žiadny platný kľúč, `rd/vydanie.py:over` každé
vydanie odmietne — bez kľúča nie je čím podpis overiť.

## Formát

- jeden súbor `*.pub` na kľúč, PEM výstup `openssl pkey -pubout` z Ed25519 kľúča;
- názov nesie informáciu o roku a poradí, napríklad `redimo-2027.pub`.
