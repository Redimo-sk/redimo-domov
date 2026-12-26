# Verejné kľúče vydaní Redima Domov

V tomto priečinku sú verejné kľúče (`*.pub`, formát PEM), ktorými domácnosť overuje podpis súpisu `SUPIS.sig` každého
vydania a zoznamu vydaní. Súkromné kľúče sem nikdy nepatria. Sú len v trezore Redima a vydávací nástroj ich nikdy nevypíše
ani neuloží na disk.

Ostré kľúče sú tu od prvého vydania, `2026.12.1`. Bez nich nástroj ostré vydanie nezostaví a domácnosť žiadne neprijme: nemá čím
overiť podpis. Povie vtedy, že vydania ešte nezačali, a zo zoznamu vydaní nič nesťahuje.

## Dva kľúče
V každom ostrom vydaní sú práve dva rôzne kľúče. Úlohu určuje poradie mien, meno nesie rok a poradie:

1. **používaný** je prvý, napríklad `redimo-2027-1.pub`; bežne sa ním podpisuje;
2. **záložný** je druhý, napríklad `redimo-2027-2.pub`; drží sa v trezore mimo bežnej prevádzky.

Domácnosť prijme podpis ktorýmkoľvek z kľúčov, ktoré má vo svojom doterajšom vydaní.

## Prechod na nový kľúč
Kľúče sa menia po jednom a nový vždy ohlási vydanie podpísané kľúčom, ktorý domácnosti už poznajú:

1. Do vydania ide doterajší záložný kľúč a nový, ktorý bude záložný. Používaný sa vyradí.
2. Vydanie podpíše ešte doterajší kľúč.
3. Od ďalšieho vydania sa podpisuje kľúčom, ktorý bol záložný.

Rovnako sa postupuje, keď sa používaný kľúč stratí alebo prezradí, len vydanie podpíše záložný. Vydanie, v ktorom neostal ani
jeden kľúč z predošlého, nástroj nezostaví a domácnosť odmietne.

## Skúšobný kľúč
Kľúč s menom `skusobny-….pub` je len na skúšanie. Vydanie s ním sa zostaví voľbou `--skusobne` a prijme ho len počítač,
ktorý má v súbore `/etc/redimo-domov/skusobny` slovo `ano`. Ostré vydanie skúšobný kľúč neobsahuje a domácnosť podpis ním
odmietne.

## Formát
Jeden súbor `*.pub` na kľúč, výstup `openssl pkey -pubout` z kľúča Ed25519.
