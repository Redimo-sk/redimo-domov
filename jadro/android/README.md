# Aplikácia Redimo Domov pre Android

Jedna aplikácia pre telefón aj tablet na stene. Obrazovky dáva server domácnosti, aplikácia k nim pridáva zámok, správy, polohu, beh na pozadí a prípravu tabletu.

- Zostavenie: `bash zostav.sh <výstupný priečinok> <číslo vydania>`. Treba Android SDK (build-tools 34.0.0, platforma android-34), Javu 17 a knižnicu ZXing core 3.5.3.
- Bez ďalšieho nastavenia vznikne skúšobná verzia s iným menom balíka, podpísaná jednorazovým kľúčom.
- Aktualizáciu aplikácia prijme len s podpisom, ktorého odtlačok je v `podpis.sha256`. Vlastné zostavenie preto nenahradí vydanú verziu.
- Poloha, beh na pozadí a zobudenie tabletu kamerou sú vypnuté, kým ich človek sám nezapne.

ZXing core je pod licenciou Apache 2.0, písmo Instrument Sans pod OFL 1.1. Ostatný kód má licenciu projektu.
